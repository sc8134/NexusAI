"""
Repository API routes for Phase 4: Repository Intelligence.
"""
import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import HttpUrl

from api.dependencies import get_current_user_id
from core.config import settings
from core.database import get_db_context
from core.exceptions import FileProcessingError
from core.logging import get_logger
from models.repository import (
    Repository,
    RepositoryFile,
    CodeSymbol,
    SymbolReference,
    RepositoryDocumentation,
    ArchitectureNode,
    ArchitectureEdge,
    RepositoryStatus,
    RepositoryType,
    Language,
    SymbolKind,
    ReferenceKind,
    DocumentationType,
)
from schemas.repository import (
    RepositoryCreate,
    RepositoryUpdate,
    RepositoryCloneRequest,
    RepositoryAnalyzeRequest,
    DocumentationGenerateRequest,
    RepositoryFileResponse,
    CodeSymbolResponse,
    SymbolReferenceResponse,
    RepositoryDocumentationResponse,
    ArchitectureNodeResponse,
    ArchitectureEdgeResponse,
    ArchitectureGraphResponse,
    LanguageStats,
    RepositoryResponse,
    RepositoryListResponse,
    RepositoryStatsResponse,
    SymbolSearchRequest,
    SymbolSearchResult,
    SymbolSearchResponse,
)
from services.repository_analyzer import get_repository_analyzer

router = APIRouter(prefix="/repositories", tags=["Repositories"])
logger = get_logger(__name__)

STORAGE_BASE = Path(settings.STORAGE_LOCAL_PATH) / "repositories"
STORAGE_BASE.mkdir(parents=True, exist_ok=True)


def _to_repo_response(repo: Repository) -> RepositoryResponse:
    """Convert Repository model to response schema."""
    return RepositoryResponse(
        id=repo.id,
        workspace_id=repo.workspace_id,
        name=repo.name,
        description=repo.description,
        repository_type=repo.repository_type,
        source_url=repo.source_url,
        local_path=repo.local_path,
        default_branch=repo.default_branch,
        commit_hash=repo.commit_hash,
        status=repo.status,
        error_message=repo.error_message,
        metadata=repo.metadata_,
        language_stats=repo.language_stats,
        file_count=repo.file_count,
        total_lines=repo.total_lines,
        created_at=repo.created_at,
        updated_at=repo.updated_at,
        indexed_at=repo.indexed_at,
    )


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
async def create_repository(
    data: RepositoryCreate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Create a new repository entry (local path or remote URL)."""
    async with get_db_context() as session:
        # Verify workspace ownership
        from models.workspace import Workspace
        result = await session.execute(
            select(Workspace).where(
                Workspace.id == data.workspace_id,
                Workspace.owner_id == user_id,
            )
        )
        workspace = result.scalar_one_or_none()
        if not workspace:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Workspace not found"},
            )

        repo = Repository(
            workspace_id=data.workspace_id,
            name=data.name,
            description=data.description,
            repository_type=data.repository_type,
            source_url=str(data.source_url) if data.source_url else None,
            local_path=data.local_path,
            default_branch=data.default_branch,
            status=RepositoryStatus.PENDING,
        )
        session.add(repo)
        await session.commit()
        await session.refresh(repo)

        logger.info("repository_created", repository_id=str(repo.id), user_id=str(user_id))
        return _to_repo_response(repo)


@router.post("/clone", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
async def clone_repository(
    data: RepositoryCloneRequest,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user_id),
    workspace_id: UUID = Query(...),
):
    """Clone a remote repository and create entry."""
    async with get_db_context() as session:
        from models.workspace import Workspace
        result = await session.execute(
            select(Workspace).where(
                Workspace.id == workspace_id,
                Workspace.owner_id == user_id,
            )
        )
        workspace = result.scalar_one_or_none()
        if not workspace:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Workspace not found"},
            )

        # Generate local path
        repo_name = data.source_url.split("/")[-1].replace(".git", "")
        local_path = STORAGE_BASE / str(workspace_id) / repo_name
        local_path.parent.mkdir(parents=True, exist_ok=True)

        repo = Repository(
            workspace_id=workspace_id,
            name=repo_name,
            description=f"Cloned from {data.source_url}",
            repository_type=RepositoryType.GITHUB,  # Detect from URL
            source_url=str(data.source_url),
            local_path=str(local_path),
            default_branch=data.branch or "main",
            status=RepositoryStatus.CLONING,
        )
        session.add(repo)
        await session.commit()
        await session.refresh(repo)

        # Clone in background
        background_tasks.add_task(
            _clone_repository_task,
            repo.id,
            str(data.source_url),
            str(local_path),
            data.branch,
            data.access_token,
        )

        logger.info("repository_clone_started", repository_id=str(repo.id), url=str(data.source_url))
        return _to_repo_response(repo)


async def _clone_repository_task(
    repo_id: UUID,
    source_url: str,
    local_path: str,
    branch: Optional[str],
    access_token: Optional[str],
):
    """Background task to clone repository."""
    async with get_db_context() as session:
        try:
            # Prepare clone URL with token if provided
            clone_url = source_url
            if access_token and "github.com" in source_url:
                clone_url = source_url.replace("https://", f"https://{access_token}@")

            # Clone
            cmd = ["git", "clone", "--depth", "1"]
            if branch:
                cmd.extend(["-b", branch])
            cmd.extend([clone_url, local_path])

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                raise RuntimeError(f"Git clone failed: {stderr.decode()}")

            # Get commit hash
            result = await asyncio.create_subprocess_exec(
                "git", "rev-parse", "HEAD",
                cwd=local_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await result.communicate()
            commit_hash = stdout.decode().strip() if result.returncode == 0 else None

            # Update status
            await session.execute(
                Repository.__table__.update()
                .where(Repository.id == repo_id)
                .values(
                    status=RepositoryStatus.PENDING,
                    commit_hash=commit_hash,
                )
            )
            await session.commit()

            logger.info("repository_cloned", repository_id=str(repo_id), path=local_path)

        except Exception as e:
            logger.error("repository_clone_failed", repository_id=str(repo_id), error=str(e))
            await session.execute(
                Repository.__table__.update()
                .where(Repository.id == repo_id)
                .values(
                    status=RepositoryStatus.FAILED,
                    error_message=str(e),
                )
            )
            await session.commit()


@router.get("", response_model=RepositoryListResponse)
async def list_repositories(
    workspace_id: UUID = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user_id: UUID = Depends(get_current_user_id),
):
    """List repositories in a workspace."""
    async with get_db_context() as session:
        from models.workspace import Workspace
        result = await session.execute(
            select(Workspace).where(
                Workspace.id == workspace_id,
                Workspace.owner_id == user_id,
            )
        )
        workspace = result.scalar_one_or_none()
        if not workspace:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Workspace not found"},
            )

        # Get total count
        count_result = await session.execute(
            select(func.count(Repository.id)).where(Repository.workspace_id == workspace_id)
        )
        total = count_result.scalar()

        # Get paginated results
        offset = (page - 1) * page_size
        result = await session.execute(
            select(Repository)
            .where(Repository.workspace_id == workspace_id)
            .order_by(Repository.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        repositories = result.scalars().all()

        return RepositoryListResponse(
            repositories=[_to_repo_response(r) for r in repositories],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )


@router.get("/{repository_id}", response_model=RepositoryResponse)
async def get_repository(
    repository_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get repository details."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )
        return _to_repo_response(repo)


@router.patch("/{repository_id}", response_model=RepositoryResponse)
async def update_repository(
    repository_id: UUID,
    data: RepositoryUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Update repository metadata."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        if data.name is not None:
            repo.name = data.name
        if data.description is not None:
            repo.description = data.description
        if data.default_branch is not None:
            repo.default_branch = data.default_branch

        await session.commit()
        await session.refresh(repo)

        return _to_repo_response(repo)


@router.delete("/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_repository(
    repository_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
    delete_files: bool = Query(False),
):
    """Delete a repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        # Optionally delete local files
        if delete_files and repo.local_path:
            try:
                shutil.rmtree(repo.local_path)
            except Exception as e:
                logger.warning("failed_to_delete_repo_files", path=repo.local_path, error=str(e))

        await session.delete(repo)
        await session.commit()


@router.post("/{repository_id}/analyze", response_model=RepositoryStatsResponse)
async def analyze_repository(
    repository_id: UUID,
    request: RepositoryAnalyzeRequest,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user_id),
):
    """Start repository analysis."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        if not repo.local_path or not Path(repo.local_path).exists():
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_STATE", "message": "Repository not cloned locally"},
            )

        # Update status
        await session.execute(
            Repository.__table__.update()
            .where(Repository.id == repository_id)
            .values(status=RepositoryStatus.PARSING)
        )
        await session.commit()

        # Run analysis in background
        analyzer = get_repository_analyzer()
        background_tasks.add_task(
            _analyze_repository_task,
            analyzer,
            repository_id,
            repo.workspace_id,
            request.include_patterns,
            request.exclude_patterns,
            request.max_file_size,
            request.languages,
        )

        return RepositoryStatsResponse(
            repository_id=repository_id,
            total_files=0,
            total_lines=0,
            total_symbols=0,
            total_references=0,
            languages=[],
            symbol_kinds={},
            complexity_score=0.0,
            documentation_coverage=0.0,
        )


async def _analyze_repository_task(
    analyzer: "RepositoryAnalyzer",
    repository_id: UUID,
    workspace_id: UUID,
    include_patterns: Optional[list[str]],
    exclude_patterns: Optional[list[str]],
    max_file_size: int,
    languages: Optional[list[Language]],
):
    """Background task for repository analysis."""
    try:
        result = await analyzer.analyze_repository(
            repository_id=repository_id,
            workspace_id=workspace_id,
            include_patterns=include_patterns,
            exclude_patterns=exclude_patterns,
            max_file_size=max_file_size,
        )
        logger.info("repository_analysis_completed", repository_id=str(repository_id), result=result.__dict__)
    except Exception as e:
        logger.error("repository_analysis_failed", repository_id=str(repository_id), error=str(e))


@router.get("/{repository_id}/stats", response_model=RepositoryStatsResponse)
async def get_repository_stats(
    repository_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get repository analysis statistics."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        # Get counts
        files_count = await session.execute(
            select(func.count(RepositoryFile.id)).where(RepositoryFile.repository_id == repository_id)
        )
        symbols_count = await session.execute(
            select(func.count(CodeSymbol.id)).where(CodeSymbol.repository_id == repository_id)
        )
        refs_count = await session.execute(
            select(func.count(SymbolReference.id)).where(SymbolReference.repository_id == repository_id)
        )

        # Get language stats
        lang_stats = []
        for lang, stats in repo.language_stats.items():
            lang_stats.append(LanguageStats(
                language=Language(lang),
                file_count=stats.get("file_count", 0),
                line_count=stats.get("line_count", 0),
                percentage=stats.get("percentage", 0),
            ))

        # Get symbol kind distribution
        kind_result = await session.execute(
            select(CodeSymbol.kind, func.count(CodeSymbol.id))
            .where(CodeSymbol.repository_id == repository_id)
            .group_by(CodeSymbol.kind)
        )
        symbol_kinds = {kind.value: count for kind, count in kind_result.all()}

        return RepositoryStatsResponse(
            repository_id=repository_id,
            total_files=files_count.scalar() or 0,
            total_lines=repo.total_lines,
            total_symbols=symbols_count.scalar() or 0,
            total_references=refs_count.scalar() or 0,
            languages=lang_stats,
            symbol_kinds=symbol_kinds,
            complexity_score=0.0,  # Would be stored in metadata
            documentation_coverage=0.0,
        )


@router.get("/{repository_id}/files", response_model=list[RepositoryFileResponse])
async def list_repository_files(
    repository_id: UUID,
    language: Optional[Language] = Query(None),
    user_id: UUID = Depends(get_current_user_id),
):
    """List files in a repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        query = select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)
        if language:
            query = query.where(RepositoryFile.language == language)

        result = await session.execute(query.order_by(RepositoryFile.relative_path))
        files = result.scalars().all()

        return [
            RepositoryFileResponse(
                id=f.id,
                repository_id=f.repository_id,
                path=f.path,
                relative_path=f.relative_path,
                language=f.language,
                size_bytes=f.size_bytes,
                line_count=f.line_count,
                content_hash=f.content_hash,
                is_binary=f.is_binary,
                is_generated=f.is_generated,
                metadata=f.metadata_,
                created_at=f.created_at,
                updated_at=f.updated_at,
            )
            for f in files
        ]


@router.get("/{repository_id}/symbols", response_model=list[CodeSymbolResponse])
async def list_repository_symbols(
    repository_id: UUID,
    kind: Optional[SymbolKind] = Query(None),
    file_id: Optional[UUID] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user_id: UUID = Depends(get_current_user_id),
):
    """List symbols in a repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        query = select(CodeSymbol).where(CodeSymbol.repository_id == repository_id)
        if kind:
            query = query.where(CodeSymbol.kind == kind)
        if file_id:
            query = query.where(CodeSymbol.file_id == file_id)

        query = query.order_by(CodeSymbol.qualified_name).offset(offset).limit(limit)
        result = await session.execute(query)
        symbols = result.scalars().all()

        return [
            CodeSymbolResponse(
                id=s.id,
                repository_id=s.repository_id,
                file_id=s.file_id,
                parent_id=s.parent_id,
                name=s.name,
                qualified_name=s.qualified_name,
                kind=s.kind,
                signature=s.signature,
                docstring=s.docstring,
                start_line=s.start_line,
                end_line=s.end_line,
                start_column=s.start_column,
                end_column=s.end_column,
                visibility=s.visibility,
                is_async=s.is_async,
                is_static=s.is_static,
                is_abstract=s.is_abstract,
                decorators=s.decorators,
                type_annotation=s.type_annotation,
                metadata=s.metadata_,
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
            for s in symbols
        ]


@router.get("/{repository_id}/symbols/search", response_model=SymbolSearchResponse)
async def search_symbols(
    repository_id: UUID,
    query: str = Query(...),
    kinds: Optional[list[SymbolKind]] = Query(None),
    languages: Optional[list[Language]] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    user_id: UUID = Depends(get_current_user_id),
):
    """Semantic search for symbols in repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

    analyzer = get_repository_analyzer()
    results = await analyzer.search_symbols(
        repository_id=repository_id,
        query=query,
        kinds=kinds,
        languages=languages,
        limit=limit,
    )

    search_results = []
    for r in results:
        symbol = r["symbol"]
        file_record = r["file"]
        search_results.append(SymbolSearchResult(
            symbol=CodeSymbolResponse(
                id=symbol.id,
                repository_id=symbol.repository_id,
                file_id=symbol.file_id,
                parent_id=symbol.parent_id,
                name=symbol.name,
                qualified_name=symbol.qualified_name,
                kind=symbol.kind,
                signature=symbol.signature,
                docstring=symbol.docstring,
                start_line=symbol.start_line,
                end_line=symbol.end_line,
                start_column=symbol.start_column,
                end_column=symbol.end_column,
                visibility=symbol.visibility,
                is_async=symbol.is_async,
                is_static=symbol.is_static,
                is_abstract=symbol.is_abstract,
                decorators=symbol.decorators,
                type_annotation=symbol.type_annotation,
                metadata=symbol.metadata_,
                created_at=symbol.created_at,
                updated_at=symbol.updated_at,
            ),
            file=RepositoryFileResponse(
                id=file_record.id,
                repository_id=file_record.repository_id,
                path=file_record.path,
                relative_path=file_record.relative_path,
                language=file_record.language,
                size_bytes=file_record.size_bytes,
                line_count=file_record.line_count,
                content_hash=file_record.content_hash,
                is_binary=file_record.is_binary,
                is_generated=file_record.is_generated,
                metadata=file_record.metadata_,
                created_at=file_record.created_at,
                updated_at=file_record.updated_at,
            ) if file_record else None,
            snippet="",  # Would need to extract from file content
            score=r["score"],
        ))

    return SymbolSearchResponse(
        results=search_results,
        total=len(search_results),
        query=query,
        latency_ms=0.0,
    )


@router.get("/{repository_id}/architecture", response_model=ArchitectureGraphResponse)
async def get_architecture_graph(
    repository_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get architecture graph for repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        # Get nodes
        nodes_result = await session.execute(
            select(ArchitectureNode).where(ArchitectureNode.repository_id == repository_id)
        )
        nodes = nodes_result.scalars().all()

        # Get edges
        edges_result = await session.execute(
            select(ArchitectureEdge).where(ArchitectureEdge.repository_id == repository_id)
        )
        edges = edges_result.scalars().all()

        return ArchitectureGraphResponse(
            nodes=[
                ArchitectureNodeResponse(
                    id=n.id,
                    repository_id=n.repository_id,
                    name=n.name,
                    qualified_name=n.qualified_name,
                    kind=n.kind,
                    description=n.description,
                    file_ids=n.file_ids,
                    symbol_ids=n.symbol_ids,
                    metadata=n.metadata_,
                    x=n.x,
                    y=n.y,
                    created_at=n.created_at,
                    updated_at=n.updated_at,
                )
                for n in nodes
            ],
            edges=[
                ArchitectureEdgeResponse(
                    id=e.id,
                    repository_id=e.repository_id,
                    source_id=e.source_id,
                    target_id=e.target_id,
                    kind=e.kind,
                    weight=e.weight,
                    metadata=e.metadata_,
                    created_at=e.created_at,
                )
                for e in edges
            ],
        )


@router.post("/{repository_id}/documentation", response_model=list[RepositoryDocumentationResponse])
async def generate_documentation(
    repository_id: UUID,
    request: DocumentationGenerateRequest,
    user_id: UUID = Depends(get_current_user_id),
):
    """Generate documentation for repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        analyzer = get_repository_analyzer()
        docs = await analyzer.generate_documentation(
            repository_id=repository_id,
            workspace_id=repo.workspace_id,
            doc_types=request.doc_types,
            target_symbols=request.target_symbols,
            format=request.format,
        )

        return [
            RepositoryDocumentationResponse(
                id=d.id,
                repository_id=d.repository_id,
                doc_type=d.doc_type,
                title=d.title,
                content=d.content,
                format=d.format,
                target_symbols=d.target_symbols,
                metadata=d.metadata_,
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in docs
        ]


@router.get("/{repository_id}/documentation", response_model=list[RepositoryDocumentationResponse])
async def list_documentation(
    repository_id: UUID,
    doc_type: Optional[DocumentationType] = Query(None),
    user_id: UUID = Depends(get_current_user_id),
):
    """List generated documentation for repository."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        query = select(RepositoryDocumentation).where(
            RepositoryDocumentation.repository_id == repository_id
        )
        if doc_type:
            query = query.where(RepositoryDocumentation.doc_type == doc_type)

        result = await session.execute(query.order_by(RepositoryDocumentation.created_at.desc()))
        docs = result.scalars().all()

        return [
            RepositoryDocumentationResponse(
                id=d.id,
                repository_id=d.repository_id,
                doc_type=d.doc_type,
                title=d.title,
                content=d.content,
                format=d.format,
                target_symbols=d.target_symbols,
                metadata=d.metadata_,
                created_at=d.created_at,
                updated_at=d.updated_at,
            )
            for d in docs
        ]


@router.get("/{repository_id}/export")
async def export_repository_analysis(
    repository_id: UUID,
    format: str = Query("json", pattern="^(json|markdown)$"),
    user_id: UUID = Depends(get_current_user_id),
):
    """Export repository analysis as JSON or Markdown."""
    async with get_db_context() as session:
        result = await session.execute(
            select(Repository)
            .join(Repository.workspace)
            .where(
                Repository.id == repository_id,
                Repository.workspace.has(owner_id=user_id),
            )
        )
        repo = result.scalar_one_or_none()
        if not repo:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Repository not found"},
            )

        # Get all data
        files_result = await session.execute(
            select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)
        )
        files = files_result.scalars().all()

        symbols_result = await session.execute(
            select(CodeSymbol).where(CodeSymbol.repository_id == repository_id)
        )
        symbols = symbols_result.scalars().all()

        docs_result = await session.execute(
            select(RepositoryDocumentation).where(RepositoryDocumentation.repository_id == repository_id)
        )
        docs = docs_result.scalars().all()

        if format == "json":
            export_data = {
                "repository": {
                    "id": str(repo.id),
                    "name": repo.name,
                    "description": repo.description,
                    "repository_type": repo.repository_type.value,
                    "source_url": repo.source_url,
                    "default_branch": repo.default_branch,
                    "commit_hash": repo.commit_hash,
                    "language_stats": repo.language_stats,
                    "file_count": repo.file_count,
                    "total_lines": repo.total_lines,
                },
                "files": [
                    {
                        "path": f.relative_path,
                        "language": f.language.value,
                        "lines": f.line_count,
                        "size": f.size_bytes,
                    }
                    for f in files
                ],
                "symbols": [
                    {
                        "name": s.name,
                        "qualified_name": s.qualified_name,
                        "kind": s.kind.value,
                        "signature": s.signature,
                        "docstring": s.docstring,
                        "file": s.file_id,
                        "line": s.start_line,
                    }
                    for s in symbols
                ],
                "documentation": [
                    {
                        "type": d.doc_type.value,
                        "title": d.title,
                        "content": d.content,
                    }
                    for d in docs
                ],
            }
            import json
            content = json.dumps(export_data, indent=2)
            media_type = "application/json"
            filename = f"{repo.name}_analysis.json"
        else:
            # Markdown export
            lines = [f"# {repo.name} - Repository Analysis", ""]
            lines.append(repo.description or "")
            lines.append("")
            lines.append(f"- **Type**: {repo.repository_type.value}")
            lines.append(f"- **Branch**: {repo.default_branch}")
            lines.append(f"- **Commit**: {repo.commit_hash or 'N/A'}")
            lines.append(f"- **Files**: {repo.file_count}")
            lines.append(f"- **Lines**: {repo.total_lines:,}")
            lines.append("")

            for d in docs:
                lines.append(f"## {d.title}")
                lines.append("")
                lines.append(d.content)
                lines.append("")

            content = "\n".join(lines)
            media_type = "text/markdown"
            filename = f"{repo.name}_analysis.md"

        return StreamingResponse(
            iter([content]),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )


# Import func for count queries
from sqlalchemy import func