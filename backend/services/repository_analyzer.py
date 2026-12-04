"""
Repository analyzer for code intelligence.

Analyzes parsed code to extract architecture, dependencies, complexity metrics,
and generates documentation.
"""
import asyncio
import hashlib
import json
import logging
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_db_context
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
    Language,
    SymbolKind,
    ReferenceKind,
    DocumentationType,
)
from services.repository_parser import (
    get_repository_parser,
    ParsedFile,
    ParsedSymbol,
    ParsedReference,
)
from services.embeddings import get_embedding_service

logger = get_logger(__name__)


@dataclass
class AnalysisResult:
    """Result of repository analysis."""
    repository_id: UUID
    files_processed: int
    symbols_extracted: int
    references_extracted: int
    architecture_nodes: int
    architecture_edges: int
    language_stats: dict
    complexity_score: float
    documentation_coverage: float
    processing_time_ms: float
    error: Optional[str] = None


class RepositoryAnalyzer:
    """
    Analyzes repository code to extract intelligence.

    Features:
    - Symbol extraction and indexing
    - Cross-reference resolution
    - Architecture graph construction
    - Complexity metrics
    - Documentation generation
    """

    def __init__(self):
        self.parser = get_repository_parser()
        self.embedding_service = get_embedding_service()

    async def analyze_repository(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        include_patterns: Optional[list[str]] = None,
        exclude_patterns: Optional[list[str]] = None,
        max_file_size: int = 1024 * 1024,
        progress_callback: Optional[callable] = None,
    ) -> AnalysisResult:
        """
        Analyze a repository end-to-end.

        Pipeline:
        1. Parse all source files
        2. Store files and symbols in database
        3. Resolve cross-references
        4. Build architecture graph
        5. Calculate metrics
        6. Generate embeddings for semantic search
        """
        start_time = time.perf_counter()

        async def update_progress(stage: str, progress: int, message: str = ""):
            if progress_callback:
                await progress_callback(stage, progress, message)

        try:
            # Get repository
            async with get_db_context() as session:
                result = await session.execute(
                    select(Repository).where(Repository.id == repository_id)
                )
                repository = result.scalar_one_or_none()
                if not repository:
                    raise ValueError(f"Repository {repository_id} not found")

                if repository.workspace_id != workspace_id:
                    raise ValueError("Repository workspace mismatch")

                repo_path = Path(repository.local_path) if repository.local_path else None
                if not repo_path or not repo_path.exists():
                    raise ValueError(f"Repository path not found: {repo_path}")

            # Stage 1: Parse files
            await update_progress("parsing", 10, "Parsing source files...")
            parsed_files = self.parser.parse_repository(
                repo_path,
                include_patterns=include_patterns,
                exclude_patterns=exclude_patterns,
                max_file_size=max_file_size,
            )

            await update_progress("parsing", 30, f"Parsed {len(parsed_files)} files")

            # Stage 2: Store files and symbols
            await update_progress("storing", 40, "Storing files and symbols...")
            files_stored, symbols_stored = await self._store_files_and_symbols(
                repository_id, workspace_id, parsed_files
            )

            await update_progress("storing", 60, f"Stored {files_stored} files, {symbols_stored} symbols")

            # Stage 3: Resolve references
            await update_progress("resolving", 70, "Resolving cross-references...")
            refs_resolved = await self._resolve_references(repository_id, workspace_id, parsed_files)

            await update_progress("resolving", 80, f"Resolved {refs_resolved} references")

            # Stage 4: Build architecture graph
            await update_progress("architecture", 85, "Building architecture graph...")
            arch_nodes, arch_edges = await self._build_architecture_graph(
                repository_id, workspace_id, parsed_files
            )

            await update_progress("architecture", 90, f"Built {arch_nodes} nodes, {arch_edges} edges")

            # Stage 5: Calculate metrics
            await update_progress("metrics", 95, "Calculating metrics...")
            language_stats, complexity_score, doc_coverage = await self._calculate_metrics(
                repository_id, workspace_id, parsed_files
            )

            # Stage 6: Generate embeddings for symbols
            await update_progress("embeddings", 98, "Generating embeddings...")
            await self._generate_symbol_embeddings(repository_id, workspace_id)

            # Update repository status
            processing_time = (time.perf_counter() - start_time) * 1000
            async with get_db_context() as session:
                await session.execute(
                    Repository.__table__.update()
                    .where(Repository.id == repository_id)
                    .values(
                        status=RepositoryStatus.INDEXED,
                        file_count=files_stored,
                        total_lines=sum(f.content.count('\n') + 1 for f in parsed_files),
                        language_stats=language_stats,
                        commit_hash=await self._get_git_commit_hash(repo_path),
                        indexed_at=func.now(),
                        error_message=None,
                    )
                )
                await session.commit()

            await update_progress("completed", 100, "Analysis complete")

            return AnalysisResult(
                repository_id=repository_id,
                files_processed=files_stored,
                symbols_extracted=symbols_stored,
                references_extracted=refs_resolved,
                architecture_nodes=arch_nodes,
                architecture_edges=arch_edges,
                language_stats=language_stats,
                complexity_score=complexity_score,
                documentation_coverage=doc_coverage,
                processing_time_ms=processing_time,
            )

        except Exception as e:
            logger.error("repository_analysis_failed", repository_id=str(repository_id), error=str(e))
            async with get_db_context() as session:
                await session.execute(
                    Repository.__table__.update()
                    .where(Repository.id == repository_id)
                    .values(
                        status=RepositoryStatus.FAILED,
                        error_message=str(e),
                    )
                )
                await session.commit()

            return AnalysisResult(
                repository_id=repository_id,
                files_processed=0,
                symbols_extracted=0,
                references_extracted=0,
                architecture_nodes=0,
                architecture_edges=0,
                language_stats={},
                complexity_score=0.0,
                documentation_coverage=0.0,
                processing_time_ms=(time.perf_counter() - start_time) * 1000,
                error=str(e),
            )

    async def _store_files_and_symbols(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        parsed_files: list[ParsedFile],
    ) -> tuple[int, int]:
        """Store parsed files and symbols in database."""
        async with get_db_context() as session:
            # Clear existing data
            await session.execute(
                delete(CodeSymbol).where(CodeSymbol.repository_id == repository_id)
            )
            await session.execute(
                delete(RepositoryFile).where(RepositoryFile.repository_id == repository_id)
            )
            await session.commit()

            files_stored = 0
            symbols_stored = 0

            for parsed_file in parsed_files:
                # Store file
                content_hash = hashlib.sha256(parsed_file.content.encode()).hexdigest()
                file_record = RepositoryFile(
                    repository_id=repository_id,
                    workspace_id=workspace_id,
                    path=parsed_file.path,
                    relative_path=parsed_file.relative_path,
                    language=parsed_file.language,
                    size_bytes=len(parsed_file.content.encode()),
                    line_count=parsed_file.content.count('\n') + 1,
                    content_hash=content_hash,
                    is_binary=False,
                    is_generated=False,
                    metadata_={
                        "imports": parsed_file.imports[:50],  # Limit imports stored
                        "exports": parsed_file.exports[:50],
                    },
                )
                session.add(file_record)
                await session.flush()

                # Store symbols
                symbol_map: dict[str, CodeSymbol] = {}
                for parsed_symbol in parsed_file.symbols:
                    symbol_record = CodeSymbol(
                        repository_id=repository_id,
                        workspace_id=workspace_id,
                        file_id=file_record.id,
                        parent_id=None,  # Will be set in second pass
                        name=parsed_symbol.name,
                        qualified_name=parsed_symbol.qualified_name,
                        kind=parsed_symbol.kind,
                        signature=parsed_symbol.signature,
                        docstring=parsed_symbol.docstring,
                        start_line=parsed_symbol.start_line,
                        end_line=parsed_symbol.end_line,
                        start_column=parsed_symbol.start_column,
                        end_column=parsed_symbol.end_column,
                        visibility=parsed_symbol.visibility,
                        is_async=parsed_symbol.is_async,
                        is_static=parsed_symbol.is_static,
                        is_abstract=parsed_symbol.is_abstract,
                        decorators=parsed_symbol.decorators,
                        type_annotation=parsed_symbol.type_annotation,
                        metadata_=parsed_symbol.metadata,
                    )
                    session.add(symbol_record)
                    await session.flush()
                    symbol_map[parsed_symbol.qualified_name] = symbol_record
                    symbols_stored += 1

                # Set parent relationships
                for parsed_symbol in parsed_file.symbols:
                    if parsed_symbol.children:
                        for child in parsed_symbol.children:
                            parent = symbol_map.get(parsed_symbol.qualified_name)
                            child_record = symbol_map.get(child.qualified_name)
                            if parent and child_record:
                                child_record.parent_id = parent.id

                files_stored += 1

            await session.commit()
            return files_stored, symbols_stored

    async def _resolve_references(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        parsed_files: list[ParsedFile],
    ) -> int:
        """Resolve cross-references between symbols."""
        async with get_db_context() as session:
            # Clear existing references
            await session.execute(
                delete(SymbolReference).where(SymbolReference.repository_id == repository_id)
            )

            # Build symbol lookup
            result = await session.execute(
                select(CodeSymbol).where(CodeSymbol.repository_id == repository_id)
            )
            symbols = result.scalars().all()
            symbol_by_name = {s.name: s for s in symbols}
            symbol_by_qualified = {s.qualified_name: s for s in symbols}

            # Build file lookup
            result = await session.execute(
                select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)
            )
            files = result.scalars().all()
            file_by_path = {f.relative_path: f for f in files}

            refs_stored = 0

            for parsed_file in parsed_files:
                file_record = file_by_path.get(parsed_file.relative_path)
                if not file_record:
                    continue

                for ref in parsed_file.references:
                    # Try to find target symbol
                    target_symbol = symbol_by_qualified.get(ref.target_qualified_name or "") \
                                  or symbol_by_name.get(ref.target_name)

                    ref_record = SymbolReference(
                        repository_id=repository_id,
                        workspace_id=workspace_id,
                        source_symbol_id=None,  # Would need source symbol mapping
                        target_symbol_id=target_symbol.id if target_symbol else None,
                        target_name=ref.target_name,
                        target_qualified_name=ref.target_qualified_name,
                        kind=ref.kind,
                        file_id=file_record.id,
                        line=ref.line,
                        column=ref.column,
                        context=ref.context,
                    )
                    session.add(ref_record)
                    refs_stored += 1

            await session.commit()
            return refs_stored

    async def _build_architecture_graph(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        parsed_files: list[ParsedFile],
    ) -> tuple[int, int]:
        """Build architecture graph from code structure."""
        async with get_db_context() as session:
            # Clear existing architecture
            await session.execute(
                delete(ArchitectureEdge).where(ArchitectureEdge.repository_id == repository_id)
            )
            await session.execute(
                delete(ArchitectureNode).where(ArchitectureNode.repository_id == repository_id)
            )

            # Group symbols by module/package
            modules = defaultdict(list)
            classes = []
            functions = []

            for parsed_file in parsed_files:
                module_name = parsed_file.relative_path.replace("/", ".").replace(".py", "")
                for symbol in parsed_file.symbols:
                    if symbol.kind in (SymbolKind.CLASS, SymbolKind.INTERFACE):
                        classes.append((module_name, symbol))
                    elif symbol.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD):
                        functions.append((module_name, symbol))
                    modules[module_name].append(symbol)

            # Create architecture nodes for modules
            node_map: dict[str, ArchitectureNode] = {}
            for module_name, symbols in modules.items():
                if not symbols:
                    continue

                node = ArchitectureNode(
                    repository_id=repository_id,
                    name=module_name.split(".")[-1],
                    qualified_name=module_name,
                    kind="module",
                    description=f"Module with {len(symbols)} symbols",
                    file_ids=[],
                    symbol_ids=[str(s.qualified_name) for s in symbols],
                    metadata_={
                        "symbol_count": len(symbols),
                        "classes": sum(1 for s in symbols if s.kind == SymbolKind.CLASS),
                        "functions": sum(1 for s in symbols if s.kind == SymbolKind.FUNCTION),
                    },
                )
                session.add(node)
                await session.flush()
                node_map[module_name] = node

            # Create edges based on imports
            edges_created = 0
            for parsed_file in parsed_files:
                source_module = parsed_file.relative_path.replace("/", ".").replace(".py", "")
                source_node = node_map.get(source_module)
                if not source_node:
                    continue

                for imp in parsed_file.imports:
                    # Try to resolve import to a module
                    for target_module, target_node in node_map.items():
                        if target_module in imp or imp in target_module:
                            if source_node.id != target_node.id:
                                edge = ArchitectureEdge(
                                    repository_id=repository_id,
                                    source_id=source_node.id,
                                    target_id=target_node.id,
                                    kind="import",
                                    weight=1.0,
                                    metadata_={"import_statement": imp},
                                )
                                session.add(edge)
                                edges_created += 1

            await session.commit()
            return len(node_map), edges_created

    async def _calculate_metrics(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        parsed_files: list[ParsedFile],
    ) -> tuple[dict, float, float]:
        """Calculate repository metrics."""
        total_files = len(parsed_files)
        total_lines = sum(f.content.count('\n') + 1 for f in parsed_files)
        total_symbols = sum(len(f.symbols) for f in parsed_files)
        total_refs = sum(len(f.references) for f in parsed_files)

        # Language stats
        lang_stats = defaultdict(lambda: {"files": 0, "lines": 0})
        for f in parsed_files:
            lang_stats[f.language.value]["files"] += 1
            lang_stats[f.language.value]["lines"] += f.content.count('\n') + 1

        language_stats = {
            lang: {
                "file_count": stats["files"],
                "line_count": stats["lines"],
                "percentage": round(stats["lines"] / total_lines * 100, 2) if total_lines > 0 else 0,
            }
            for lang, stats in lang_stats.items()
        }

        # Complexity score (simplified)
        # Based on: symbols per file, nesting depth, reference density
        avg_symbols_per_file = total_symbols / total_files if total_files > 0 else 0
        ref_density = total_refs / total_symbols if total_symbols > 0 else 0

        complexity_score = min(100, (avg_symbols_per_file * 2) + (ref_density * 50))

        # Documentation coverage
        documented_symbols = sum(
            1 for f in parsed_files for s in f.symbols if s.docstring
        )
        doc_coverage = (documented_symbols / total_symbols * 100) if total_symbols > 0 else 0

        return language_stats, complexity_score, doc_coverage

    async def _generate_symbol_embeddings(
        self,
        repository_id: UUID,
        workspace_id: UUID,
    ):
        """Generate embeddings for symbols for semantic search."""
        async with get_db_context() as session:
            result = await session.execute(
                select(CodeSymbol).where(
                    CodeSymbol.repository_id == repository_id,
                    CodeSymbol.kind.in_([
                        SymbolKind.CLASS,
                        SymbolKind.FUNCTION,
                        SymbolKind.METHOD,
                        SymbolKind.INTERFACE,
                    ])
                )
            )
            symbols = result.scalars().all()

            if not symbols:
                return

            # Prepare texts for embedding
            texts = []
            symbol_ids = []
            for symbol in symbols:
                text_parts = [
                    f"{symbol.kind.value}: {symbol.name}",
                    symbol.signature or "",
                    symbol.docstring or "",
                ]
                text = " ".join(p for p in text_parts if p)
                if text.strip():
                    texts.append(text)
                    symbol_ids.append(symbol.id)

            if not texts:
                return

            # Generate embeddings in batches
            batch_size = 32
            for i in range(0, len(texts), batch_size):
                batch_texts = texts[i:i + batch_size]
                batch_ids = symbol_ids[i:i + batch_size]

                try:
                    result = await self.embedding_service.embed(batch_texts)
                    for symbol_id, embedding in zip(batch_ids, result.embeddings):
                        await session.execute(
                            CodeSymbol.__table__.update()
                            .where(CodeSymbol.id == symbol_id)
                            .values(embedding=embedding)
                        )
                except Exception as e:
                    logger.warning("symbol_embedding_failed", error=str(e))

            await session.commit()

    async def _get_git_commit_hash(self, repo_path: Path) -> Optional[str]:
        """Get current git commit hash."""
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        return None

    async def generate_documentation(
        self,
        repository_id: UUID,
        workspace_id: UUID,
        doc_types: list[DocumentationType],
        target_symbols: Optional[list[str]] = None,
        format: str = "markdown",
    ) -> list[RepositoryDocumentation]:
        """Generate documentation for repository."""
        async with get_db_context() as session:
            # Get repository and symbols
            result = await session.execute(
                select(Repository).where(Repository.id == repository_id)
            )
            repository = result.scalar_one_or_none()
            if not repository:
                raise ValueError(f"Repository {repository_id} not found")

            # Get symbols
            query = select(CodeSymbol).where(CodeSymbol.repository_id == repository_id)
            if target_symbols:
                query = query.where(CodeSymbol.qualified_name.in_(target_symbols))
            result = await session.execute(query)
            symbols = result.scalars().all()

            # Get files
            result = await session.execute(
                select(RepositoryFile).where(RepositoryFile.repository_id == repository_id)
            )
            files = result.scalars().all()

            generated_docs = []

            for doc_type in doc_types:
                content = await self._generate_doc_content(
                    doc_type, repository, symbols, files, target_symbols
                )

                doc = RepositoryDocumentation(
                    repository_id=repository_id,
                    doc_type=doc_type,
                    title=self._get_doc_title(doc_type, repository.name),
                    content=content,
                    format=format,
                    target_symbols=target_symbols or [],
                    metadata_={
                        "generated_at": time.time(),
                        "symbol_count": len(symbols),
                        "file_count": len(files),
                    },
                )
                session.add(doc)
                generated_docs.append(doc)

            await session.commit()
            return generated_docs

    def _get_doc_title(self, doc_type: DocumentationType, repo_name: str) -> str:
        """Get title for documentation type."""
        titles = {
            DocumentationType.OVERVIEW: f"{repo_name} - Overview",
            DocumentationType.ARCHITECTURE: f"{repo_name} - Architecture",
            DocumentationType.API_REFERENCE: f"{repo_name} - API Reference",
            DocumentationType.MODULE_GUIDE: f"{repo_name} - Module Guide",
            DocumentationType.CLASS_GUIDE: f"{repo_name} - Class Reference",
            DocumentationType.FUNCTION_GUIDE: f"{repo_name} - Function Reference",
            DocumentationType.DEPENDENCY_GRAPH: f"{repo_name} - Dependency Graph",
            DocumentationType.USAGE_EXAMPLE: f"{repo_name} - Usage Examples",
        }
        return titles.get(doc_type, f"{repo_name} - Documentation")

    async def _generate_doc_content(
        self,
        doc_type: DocumentationType,
        repository: Repository,
        symbols: list[CodeSymbol],
        files: list[RepositoryFile],
        target_symbols: Optional[list[str]],
    ) -> str:
        """Generate documentation content based on type."""
        if doc_type == DocumentationType.OVERVIEW:
            return self._generate_overview(repository, symbols, files)
        elif doc_type == DocumentationType.ARCHITECTURE:
            return self._generate_architecture_doc(repository, symbols, files)
        elif doc_type == DocumentationType.API_REFERENCE:
            return self._generate_api_reference(symbols)
        elif doc_type == DocumentationType.MODULE_GUIDE:
            return self._generate_module_guide(symbols, files)
        elif doc_type == DocumentationType.CLASS_GUIDE:
            return self._generate_class_guide(symbols)
        elif doc_type == DocumentationType.FUNCTION_GUIDE:
            return self._generate_function_guide(symbols)
        elif doc_type == DocumentationType.DEPENDENCY_GRAPH:
            return self._generate_dependency_graph(symbols)
        elif doc_type == DocumentationType.USAGE_EXAMPLE:
            return self._generate_usage_examples(symbols)
        return ""

    def _generate_overview(self, repository: Repository, symbols: list[CodeSymbol], files: list[RepositoryFile]) -> str:
        """Generate overview documentation."""
        lines = [
            f"# {repository.name}",
            "",
            repository.description or "No description provided.",
            "",
            "## Statistics",
            "",
            f"- **Files**: {len(files)}",
            f"- **Total Lines**: {sum(f.line_count for f in files):,}",
            f"- **Symbols**: {len(symbols)}",
            f"- **Classes**: {sum(1 for s in symbols if s.kind == SymbolKind.CLASS)}",
            f"- **Functions**: {sum(1 for s in symbols if s.kind == SymbolKind.FUNCTION)}",
            f"- **Interfaces**: {sum(1 for s in symbols if s.kind == SymbolKind.INTERFACE)}",
            "",
            "## Languages",
            "",
        ]

        for lang, stats in repository.language_stats.items():
            lines.append(f"- **{lang}**: {stats.get('file_count', 0)} files, {stats.get('line_count', 0)} lines")

        lines.extend([
            "",
            "## Top-Level Modules",
            "",
        ])

        # Group by top-level module
        modules = defaultdict(list)
        for symbol in symbols:
            parts = symbol.qualified_name.split(".")
            if len(parts) > 1:
                modules[parts[0]].append(symbol)

        for module, syms in sorted(modules.items()):
            lines.append(f"- **{module}**: {len(syms)} symbols")

        return "\n".join(lines)

    def _generate_architecture_doc(self, repository: Repository, symbols: list[CodeSymbol], files: list[RepositoryFile]) -> str:
        """Generate architecture documentation."""
        lines = [
            f"# {repository.name} - Architecture",
            "",
            "## High-Level Structure",
            "",
        ]

        # Group by module
        modules = defaultdict(list)
        for symbol in symbols:
            parts = symbol.qualified_name.split(".")
            if len(parts) > 1:
                modules[parts[0]].append(symbol)
            else:
                modules["__root__"].append(symbol)

        for module, syms in sorted(modules.items()):
            if module == "__root__":
                lines.append("### Root Module")
            else:
                lines.append(f"### Module: {module}")
            lines.append("")

            classes = [s for s in syms if s.kind == SymbolKind.CLASS]
            interfaces = [s for s in syms if s.kind == SymbolKind.INTERFACE]
            functions = [s for s in syms if s.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)]

            if classes:
                lines.append("#### Classes")
                for cls in classes:
                    lines.append(f"- **{cls.name}** ({cls.start_line}-{cls.end_line})")
                    if cls.docstring:
                        lines.append(f"  - {cls.docstring[:100]}...")
                lines.append("")

            if interfaces:
                lines.append("#### Interfaces")
                for iface in interfaces:
                    lines.append(f"- **{iface.name}**")
                lines.append("")

            if functions:
                lines.append("#### Functions")
                for func in functions[:10]:  # Limit
                    lines.append(f"- **{func.name}**{func.signature or ''}")
                if len(functions) > 10:
                    lines.append(f"  ... and {len(functions) - 10} more")
                lines.append("")

        return "\n".join(lines)

    def _generate_api_reference(self, symbols: list[CodeSymbol]) -> str:
        """Generate API reference documentation."""
        lines = ["# API Reference", ""]

        # Group by kind
        by_kind = defaultdict(list)
        for s in symbols:
            by_kind[s.kind].append(s)

        for kind in [SymbolKind.CLASS, SymbolKind.INTERFACE, SymbolKind.FUNCTION, SymbolKind.METHOD]:
            syms = by_kind.get(kind, [])
            if not syms:
                continue

            lines.append(f"## {kind.value.title()}s")
            lines.append("")

            for sym in sorted(syms, key=lambda s: s.name):
                lines.append(f"### {sym.name}")
                lines.append("")
                if sym.signature:
                    lines.append(f"```")
                    lines.append(sym.signature)
                    lines.append(f"```")
                    lines.append("")
                if sym.docstring:
                    lines.append(sym.docstring)
                    lines.append("")
                lines.append(f"*Defined at line {sym.start_line}-{sym.end_line}*")
                lines.append("")

        return "\n".join(lines)

    def _generate_module_guide(self, symbols: list[CodeSymbol], files: list[RepositoryFile]) -> str:
        """Generate module guide."""
        lines = ["# Module Guide", ""]

        modules = defaultdict(list)
        for symbol in symbols:
            parts = symbol.qualified_name.split(".")
            if len(parts) > 1:
                modules[parts[0]].append(symbol)

        for module, syms in sorted(modules.items()):
            lines.append(f"## {module}")
            lines.append("")

            classes = [s for s in syms if s.kind == SymbolKind.CLASS]
            functions = [s for s in syms if s.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)]

            if classes:
                lines.append("### Classes")
                for cls in classes:
                    lines.append(f"- **{cls.name}**: {cls.docstring or 'No description'}")
                lines.append("")

            if functions:
                lines.append("### Functions")
                for func in functions:
                    lines.append(f"- **{func.name}**{func.signature or ''}")
                lines.append("")

        return "\n".join(lines)

    def _generate_class_guide(self, symbols: list[CodeSymbol]) -> str:
        """Generate class reference guide."""
        lines = ["# Class Reference", ""]

        classes = [s for s in symbols if s.kind in (SymbolKind.CLASS, SymbolKind.INTERFACE)]

        for cls in sorted(classes, key=lambda s: s.name):
            lines.append(f"## {cls.name}")
            lines.append("")
            if cls.signature:
                lines.append(f"```")
                lines.append(cls.signature)
                lines.append(f"```")
                lines.append("")
            if cls.docstring:
                lines.append(cls.docstring)
                lines.append("")

            # Methods
            methods = [s for s in symbols if s.parent_id == cls.id or s.qualified_name.startswith(cls.qualified_name + ".")]
            if methods:
                lines.append("### Methods")
                for method in methods:
                    lines.append(f"- **{method.name}**{method.signature or ''}")
                    if method.docstring:
                        lines.append(f"  {method.docstring[:100]}...")
                lines.append("")

        return "\n".join(lines)

    def _generate_function_guide(self, symbols: list[CodeSymbol]) -> str:
        """Generate function reference guide."""
        lines = ["# Function Reference", ""]

        functions = [s for s in symbols if s.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)]

        for func in sorted(functions, key=lambda s: s.name):
            lines.append(f"## {func.name}")
            lines.append("")
            if func.signature:
                lines.append(f"```")
                lines.append(func.signature)
                lines.append(f"```")
                lines.append("")
            if func.docstring:
                lines.append(func.docstring)
                lines.append("")

        return "\n".join(lines)

    def _generate_dependency_graph(self, symbols: list[CodeSymbol]) -> str:
        """Generate dependency graph documentation (Mermaid)."""
        lines = [
            "# Dependency Graph",
            "",
            "```mermaid",
            "graph TD",
        ]

        # Create nodes for classes
        classes = [s for s in symbols if s.kind == SymbolKind.CLASS]
        for i, cls in enumerate(classes):
            lines.append(f"    {cls.name}[{cls.name}]")

        # Add edges (simplified - based on name references)
        for cls in classes:
            for other in classes:
                if cls != other and other.name.lower() in (cls.docstring or "").lower():
                    lines.append(f"    {cls.name} --> {other.name}")

        lines.extend([
            "```",
            "",
            "*Generated from code analysis*",
        ])

        return "\n".join(lines)

    def _generate_usage_examples(self, symbols: list[CodeSymbol]) -> str:
        """Generate usage examples."""
        lines = ["# Usage Examples", ""]

        # Find classes with public methods
        classes = [s for s in symbols if s.kind == SymbolKind.CLASS]

        for cls in classes[:5]:  # Limit to 5 classes
            public_methods = [
                s for s in symbols
                if s.kind == SymbolKind.METHOD and s.qualified_name.startswith(cls.qualified_name + ".")
                and s.visibility == "public"
            ]

            if public_methods:
                lines.append(f"## Using {cls.name}")
                lines.append("")
                lines.append("```python")
                lines.append(f"from module import {cls.name}")
                lines.append("")
                lines.append(f"obj = {cls.name}()")
                for method in public_methods[:3]:
                    lines.append(f"obj.{method.name}()")
                lines.append("```")
                lines.append("")

        return "\n".join(lines)

    async def search_symbols(
        self,
        repository_id: UUID,
        query: str,
        kinds: Optional[list[SymbolKind]] = None,
        languages: Optional[list[Language]] = None,
        limit: int = 20,
    ) -> list[dict]:
        """Search symbols semantically."""
        # Get symbols with embeddings
        async with get_db_context() as session:
            query_stmt = select(CodeSymbol).where(
                CodeSymbol.repository_id == repository_id,
                CodeSymbol.embedding.is_not(None),
            )
            if kinds:
                query_stmt = query_stmt.where(CodeSymbol.kind.in_(kinds))
            result = await session.execute(query_stmt)
            symbols = result.scalars().all()

            if not symbols:
                return []

            # Generate query embedding
            query_embedding = await self.embedding_service.embed_single(query)

            # Compute similarities
            scored = []
            for symbol in symbols:
                if symbol.embedding:
                    similarity = self._cosine_similarity(query_embedding, symbol.embedding)
                    scored.append((symbol, similarity))

            scored.sort(key=lambda x: x[1], reverse=True)

            results = []
            for symbol, score in scored[:limit]:
                # Get file info
                file_result = await session.execute(
                    select(RepositoryFile).where(RepositoryFile.id == symbol.file_id)
                )
                file_record = file_result.scalar_one_or_none()

                results.append({
                    "symbol": symbol,
                    "file": file_record,
                    "score": score,
                })

            return results

    def _cosine_similarity(self, a: list[float], b: list[float]) -> float:
        """Calculate cosine similarity."""
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)


# Singleton instance
_repository_analyzer: Optional[RepositoryAnalyzer] = None


def get_repository_analyzer() -> RepositoryAnalyzer:
    """Get or create the global repository analyzer instance."""
    global _repository_analyzer
    if _repository_analyzer is None:
        _repository_analyzer = RepositoryAnalyzer()
    return _repository_analyzer