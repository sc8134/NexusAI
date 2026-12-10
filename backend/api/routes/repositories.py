"""
Repository API routes: dual mode.

Mock mode (APP_MODE=mock): in-memory store seeded with one demo entry.
Real mode (APP_MODE=real): PostgreSQL via SQLAlchemy, falls back to mock on
                           DB error so the app never hard-crashes.

Response objects always include the full field set expected by
RepositoriesPage.tsx so the UI renders without TypeError.
"""
import logging
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from core.mode import is_mock_mode
from engine.repository_analyzer import (
    analyze_repository,
    get_file_tree,
    get_language_stats,
    get_recent_commits,
    generate_summary,
    search_code,
)

router = APIRouter()
logger = logging.getLogger("nexusai.repositories")

# ---------------------------------------------------------------------------
# Shape helper
# ---------------------------------------------------------------------------

_NOW_STATIC = "2025-01-01T00:00:00Z"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_repo(
    repo_id: str,
    name: str,
    path: str = "",
    url: str = "",
    description: str = "",
    workspace_id: str = "",
    repository_type: str = "local",
    status: str = "pending",
    created_at: str | None = None,
    default_branch: str = "main",
    commit_hash: str | None = None,
    file_count: int = 0,
    total_lines: int = 0,
    language_stats: dict | None = None,
) -> dict:
    """Return a repository dict with all fields expected by the frontend."""
    ts = created_at or _now_iso()
    return {
        "id": repo_id,
        "name": name,
        "path": path,
        "local_path": path,
        "url": url,
        "source_url": url,
        "description": description,
        "workspace_id": workspace_id,
        "repository_type": repository_type,
        "default_branch": default_branch,
        "commit_hash": commit_hash,
        "status": status,
        "error_message": None,
        "metadata": {},
        "language_stats": language_stats or {},
        "file_count": file_count,
        "total_lines": total_lines,
        "analyzed": status == "indexed",
        "analysis": None,
        "created_at": ts,
        "updated_at": ts,
        "indexed_at": ts if status == "indexed" else None,
    }


def _orm_to_dict(repo) -> dict:
    """Convert a Repository ORM object to a frontend-compatible dict."""
    return _make_repo(
        repo_id=str(repo.id),
        name=repo.name,
        path=repo.local_path or "",
        url=repo.source_url or "",
        description=repo.description or "",
        workspace_id=str(repo.workspace_id),
        repository_type=repo.repository_type.value if hasattr(repo.repository_type, "value") else str(repo.repository_type),
        status=repo.status.value if hasattr(repo.status, "value") else str(repo.status),
        created_at=repo.created_at.isoformat() if repo.created_at else _now_iso(),
        default_branch=repo.default_branch or "main",
        commit_hash=repo.commit_hash,
        file_count=repo.file_count or 0,
        total_lines=repo.total_lines or 0,
        language_stats=repo.language_stats or {},
    )


# ---------------------------------------------------------------------------
# In-memory mock store
# ---------------------------------------------------------------------------

repositories_store: dict[str, dict] = {
    "demo-repo-1": _make_repo(
        repo_id="demo-repo-1",
        name="NexusAI",
        path="c:/Users/sc813/OneDrive/Desktop/Projects/Nexus/nexus-ai",
        url="https://github.com/sc8134/NexusAI",
        description="NexusAI backend repository",
        workspace_id="demo-workspace-1",
        repository_type="github",
        created_at=_NOW_STATIC,
    )
}


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Repository not found")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("", status_code=201)
async def create_repository(data: dict):
    """Register a local path or URL."""
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository, RepositoryType, RepositoryStatus

            async with get_db_context() as db:
                repo_type_str = data.get("repository_type", "local")
                try:
                    repo_type = RepositoryType(repo_type_str)
                except ValueError:
                    repo_type = RepositoryType.LOCAL

                ws_id_str = data.get("workspace_id", "") or str(uuid4())

                repo = Repository(
                    workspace_id=ws_id_str,
                    name=data.get("name", "Unnamed"),
                    description=data.get("description", ""),
                    repository_type=repo_type,
                    source_url=data.get("url", data.get("source_url", "")),
                    local_path=data.get("path", data.get("local_path", "")),
                    default_branch=data.get("default_branch", "main"),
                    status=RepositoryStatus.PENDING,
                )
                db.add(repo)
                await db.commit()
                await db.refresh(repo)
            return _orm_to_dict(repo)
        except Exception as exc:
            logger.warning("create_repository real-mode error, using mock: %s", exc)

    repo_id = str(uuid4())
    repo = _make_repo(
        repo_id=repo_id,
        name=data.get("name", "Unnamed"),
        path=data.get("path", data.get("local_path", "")),
        url=data.get("url", data.get("source_url", "")),
        description=data.get("description", ""),
        workspace_id=data.get("workspace_id", ""),
        repository_type=data.get("repository_type", "local"),
    )
    repositories_store[repo_id] = repo
    return repo


@router.post("/clone", status_code=201)
async def clone_repository(data: dict, background_tasks: BackgroundTasks):
    """Accept a clone request; store with status 'cloning' then git clone in background."""
    source_url: str = data.get("source_url", data.get("url", ""))
    repo_name = source_url.rstrip("/").split("/")[-1].replace(".git", "") or "cloned-repo"
    branch = data.get("branch", "main")
    workspace_id = data.get("workspace_id", "")

    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository, RepositoryType, RepositoryStatus

            async with get_db_context() as db:
                repo = Repository(
                    workspace_id=workspace_id or str(uuid4()),
                    name=repo_name,
                    description=f"Cloned from {source_url}",
                    repository_type=RepositoryType.GITHUB,
                    source_url=source_url,
                    local_path="",
                    default_branch=branch,
                    status=RepositoryStatus.CLONING,
                )
                db.add(repo)
                await db.commit()
                await db.refresh(repo)
            repo_id = str(repo.id)
            background_tasks.add_task(_clone_and_index, repo_id, source_url, branch, workspace_id)
            return _orm_to_dict(repo)
        except Exception as exc:
            logger.warning("clone_repository real-mode error, using mock: %s", exc)

    repo_id = str(uuid4())
    repo = _make_repo(
        repo_id=repo_id,
        name=repo_name,
        url=source_url,
        description=f"Cloned from {source_url}",
        workspace_id=workspace_id,
        repository_type="github",
        status="cloning",
        default_branch=branch,
    )
    repositories_store[repo_id] = repo
    return repo


@router.get("")
async def list_repositories():
    """List all repositories."""
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select

            async with get_db_context() as db:
                result = await db.execute(select(Repository).order_by(Repository.updated_at.desc()))
                rows = result.scalars().all()
            items = [_orm_to_dict(r) for r in rows]
            return {"repositories": items, "total": len(items)}
        except Exception as exc:
            logger.warning("list_repositories real-mode error, using mock: %s", exc)

    items = list(repositories_store.values())
    return {"repositories": items, "total": len(items)}


@router.get("/{repo_id}")
async def get_repository(repo_id: str):
    """Get a single repository."""
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Repository).where(Repository.id == repo_id)
                )
                repo = result.scalar_one_or_none()
            if repo:
                return _orm_to_dict(repo)
        except (ValueError, Exception) as exc:
            if not isinstance(exc, ValueError):
                logger.warning("get_repository real-mode error, using mock: %s", exc)

    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return repo


@router.delete("/{repo_id}", status_code=204)
async def delete_repository(repo_id: str):
    """Remove a repository."""
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Repository).where(Repository.id == repo_id)
                )
                repo = result.scalar_one_or_none()
                if repo:
                    await db.delete(repo)
                    await db.commit()
                    return
        except ValueError:
            pass
        except Exception as exc:
            logger.warning("delete_repository real-mode error, using mock: %s", exc)

    if repo_id not in repositories_store:
        raise _not_found()
    del repositories_store[repo_id]


@router.post("/{repo_id}/analyze")
async def analyze_repo(repo_id: str):
    """Run filesystem analysis and store the result."""
    # Resolve repo path from either DB or mock store
    repo_path = ""
    workspace_id = ""

    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository, RepositoryStatus
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Repository).where(Repository.id == repo_id)
                )
                repo = result.scalar_one_or_none()
                if repo:
                    repo_path = repo.local_path or ""
                    workspace_id = str(repo.workspace_id)
        except Exception as exc:
            logger.warning("analyze_repo db lookup error: %s", exc)
    else:
        entry = repositories_store.get(repo_id)
        if entry:
            repo_path = entry.get("path", "")
            workspace_id = entry.get("workspace_id", "")

    if not repo_path:
        raise _not_found()

    result = analyze_repository(repo_path, workspace_id)
    file_count = result.get("file_count", 0)
    line_count = result.get("line_count", 0)
    languages = result.get("languages", {})

    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository, RepositoryStatus
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                res = await db.execute(
                    select(Repository).where(Repository.id == repo_id)
                )
                repo = res.scalar_one_or_none()
                if repo:
                    repo.status = RepositoryStatus.INDEXED
                    repo.file_count = file_count
                    repo.total_lines = line_count
                    repo.language_stats = languages
                    repo.indexed_at = datetime.now(timezone.utc)
                    await db.commit()
        except Exception as exc:
            logger.warning("analyze_repo db update error: %s", exc)
    else:
        if repo_id in repositories_store:
            repositories_store[repo_id]["status"] = "indexed"
            repositories_store[repo_id]["file_count"] = file_count
            repositories_store[repo_id]["total_lines"] = line_count
            repositories_store[repo_id]["language_stats"] = languages
            repositories_store[repo_id]["analyzed"] = True
            repositories_store[repo_id]["updated_at"] = _now_iso()

    return result


@router.get("/{repo_id}/tree")
async def get_tree(repo_id: str):
    """Return the file tree (max depth 3)."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise _not_found()
    return {"tree": get_file_tree(repo_path)}


@router.get("/{repo_id}/stats")
async def get_stats(repo_id: str):
    """Return language statistics."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise _not_found()
    return {"stats": get_language_stats(repo_path)}


@router.get("/{repo_id}/commits")
async def get_commits(repo_id: str):
    """Return recent git commits."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise _not_found()
    return {"commits": get_recent_commits(repo_path)}


@router.get("/{repo_id}/stats")
async def get_repo_stats(repo_id: str):
    """Return language stats and code metrics."""
    repo_path = await _resolve_path(repo_id)
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select
            async with get_db_context() as db:
                repo = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
            if repo:
                langs = repo.language_stats or {}
                total_lines = repo.total_lines or 0
                total_files = repo.file_count or 0
                languages = [{"language": k, "file_count": v.get("files", 0) if isinstance(v, dict) else 0,
                               "line_count": v.get("lines", 0) if isinstance(v, dict) else 0,
                               "percentage": v.get("percentage", 0) if isinstance(v, dict) else 0}
                              for k, v in langs.items()]
                return {
                    "repository_id": repo_id,
                    "total_files": total_files,
                    "total_lines": total_lines,
                    "total_symbols": 0,
                    "total_references": 0,
                    "complexity_score": 0.0,
                    "documentation_coverage": 0.0,
                    "languages": languages,
                    "symbol_kinds": {},
                }
        except Exception as exc:
            logger.warning("get_repo_stats error: %s", exc)
    if repo_path:
        stats = get_language_stats(repo_path)
        return {
            "repository_id": repo_id,
            "total_files": sum(v.get("files", 0) for v in stats.values()) if isinstance(stats, dict) else 0,
            "total_lines": sum(v.get("lines", 0) for v in stats.values()) if isinstance(stats, dict) else 0,
            "total_symbols": 0,
            "total_references": 0,
            "complexity_score": 0.0,
            "documentation_coverage": 0.0,
            "languages": [{"language": k, "file_count": v.get("files", 0), "line_count": v.get("lines", 0), "percentage": v.get("percentage", 0)} for k, v in (stats if isinstance(stats, dict) else {}).items()],
            "symbol_kinds": {},
        }
    raise _not_found()


@router.get("/{repo_id}/files")
async def get_files(repo_id: str, language: str = ""):
    """Return list of repository files."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        return []
    tree = get_file_tree(repo_path)
    return tree


@router.get("/{repo_id}/symbols")
async def get_symbols(repo_id: str, kind: str = "", limit: int = 200):
    """Return code symbols (empty until full tree-sitter analysis is wired)."""
    return []


@router.get("/{repo_id}/symbols/search")
async def search_symbols(repo_id: str, query: str = ""):
    """Search symbols by name."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path or not query:
        return {"results": []}
    results = search_code(repo_path, query)
    return {"results": results}


@router.get("/{repo_id}/architecture")
async def get_architecture(repo_id: str):
    """Return architecture graph (nodes + edges)."""
    return {"nodes": [], "edges": []}


@router.get("/{repo_id}/documentation")
async def get_documentation(repo_id: str, doc_type: str = ""):
    """Return generated documentation."""
    return []


@router.post("/{repo_id}/documentation")
async def create_documentation(repo_id: str, data: dict = {}):
    """Generate documentation (runs generate_summary)."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise HTTPException(status_code=409, detail={"code": "NOT_READY", "message": "Repository not yet cloned/indexed."})
    summary = generate_summary(repo_path)
    return [{"id": "doc-1", "doc_type": "overview", "title": "Overview", "content": summary, "format": "markdown", "created_at": _now_iso(), "updated_at": _now_iso()}]


@router.get("/{repo_id}/export")
async def export_repo(repo_id: str, format: str = "json"):
    """Export repository analysis."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise _not_found()
    stats = get_language_stats(repo_path)
    if format == "markdown":
        lines = [f"# Repository Analysis\n"]
        for lang, data in (stats if isinstance(stats, dict) else {}).items():
            lines.append(f"- **{lang}**: {data.get('files', 0)} files, {data.get('lines', 0)} lines")
        return "\n".join(lines)
    return {"repository_id": repo_id, "language_stats": stats}
    """Full-text search across repository source files."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        raise _not_found()
    return {"results": search_code(repo_path, q)}


@router.post("/{repo_id}/docs")
async def generate_docs(repo_id: str):
    """Generate a plain-text summary for the repository."""
    repo_path = await _resolve_path(repo_id)
    if not repo_path:
        # Check if it's still cloning
        if not is_mock_mode():
            try:
                from core.database import get_db_context
                from models.repository import Repository
                from sqlalchemy import select
                async with get_db_context() as db:
                    repo = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
                if repo and repo.status.value == "cloning":
                    raise HTTPException(status_code=409, detail={"code": "STILL_CLONING", "message": "Repository is still being cloned. Please wait."})
            except HTTPException:
                raise
            except Exception:
                pass
        raise _not_found()
    return {"summary": generate_summary(repo_path)}


# ---------------------------------------------------------------------------
# Background: git clone + analyze
# ---------------------------------------------------------------------------

async def _clone_and_index(repo_id: str, source_url: str, branch: str, workspace_id: str) -> None:
    """Clone the repo to disk then run analysis and mark indexed."""
    import os
    import subprocess
    from core.database import get_db_context
    from models.repository import Repository, RepositoryStatus
    from sqlalchemy import select

    # Clone destination: backend/storage/repos/<repo_id>
    storage_root = os.path.join(os.path.dirname(__file__), "..", "..", "storage", "repos")
    os.makedirs(storage_root, exist_ok=True)
    clone_path = os.path.abspath(os.path.join(storage_root, repo_id))

    try:
        # Run git clone
        logger.info("Cloning %s → %s", source_url, clone_path)
        result = subprocess.run(
            ["git", "clone", "--branch", branch, "--depth", "1", source_url, clone_path],
            capture_output=True, text=True, timeout=300
        )
        if result.returncode != 0:
            # Try without branch (default branch)
            result = subprocess.run(
                ["git", "clone", "--depth", "1", source_url, clone_path],
                capture_output=True, text=True, timeout=300
            )
        if result.returncode != 0:
            raise RuntimeError(f"git clone failed: {result.stderr}")

        # Get HEAD commit hash
        commit = subprocess.run(
            ["git", "-C", clone_path, "rev-parse", "HEAD"],
            capture_output=True, text=True
        ).stdout.strip()

        # Run analysis
        analysis = analyze_repository(clone_path, workspace_id)
        file_count = analysis.get("file_count", 0)
        total_lines = analysis.get("line_count", 0)
        language_stats = analysis.get("languages", {})

        # Update DB
        async with get_db_context() as db:
            repo = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
            if repo:
                repo.local_path = clone_path
                repo.commit_hash = commit
                repo.status = RepositoryStatus.INDEXED
                repo.file_count = file_count
                repo.total_lines = total_lines
                repo.language_stats = language_stats
                repo.indexed_at = datetime.now(timezone.utc)
                await db.commit()
                logger.info("Repo %s cloned and indexed (%s files)", repo_id, file_count)

    except Exception as exc:
        logger.error("Clone failed for repo %s: %s", repo_id, exc)
        try:
            async with get_db_context() as db:
                repo = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
                if repo:
                    repo.status = RepositoryStatus.FAILED
                    repo.error_message = str(exc)
                    await db.commit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _resolve_path(repo_id: str) -> str:
    """Return the local path for a repo, checking DB then mock store."""
    if not is_mock_mode():
        try:
            import uuid as _uuid
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select

            async with get_db_context() as db:
                res = await db.execute(
                    select(Repository).where(Repository.id == repo_id)
                )
                r = res.scalar_one_or_none()
                if r and r.local_path:
                    return r.local_path
        except Exception:
            pass

    entry = repositories_store.get(repo_id)
    return entry.get("path", "") if entry else ""


