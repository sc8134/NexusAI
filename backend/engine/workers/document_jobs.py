"""
Concrete deterministic workers.

Each worker wraps one engine capability. No LLM calls: these are the
reliable workhorses the coordinator leans on; Ollama only boosts later.
"""
import asyncio
from typing import Optional
from uuid import UUID

from core.logging import get_logger
from engine.workers.base import Worker

logger = get_logger(__name__)


class DocumentProcessingWorker(Worker):
    """Parse -> chunk -> embed -> store for one document."""

    job_type = "process_document"

    async def run(self, payload: dict) -> dict:
        from engine.document_processor import get_document_processor

        document_id = UUID(payload["document_id"])
        workspace_id = UUID(payload["workspace_id"])
        reprocess = bool(payload.get("reprocess", False))

        processor = get_document_processor()
        if reprocess:
            result = await processor.reprocess_document(document_id, workspace_id)
        else:
            result = await processor.process_document(document_id, workspace_id)

        return {
            "success": result.success,
            "chunk_count": result.chunk_count,
            "total_tokens": result.total_tokens,
            "processing_time_ms": result.processing_time_ms,
            "error": result.error,
        }


class GraphBuildWorker(Worker):
    """Build (or incrementally update) a workspace knowledge graph."""

    job_type = "build_knowledge_graph"

    async def run(self, payload: dict) -> dict:
        from engine.knowledge_graph import build_knowledge_graph

        workspace_id = payload["workspace_id"]
        incremental = bool(payload.get("incremental", False))

        summary = await build_knowledge_graph(workspace_id, incremental=incremental)
        return {
            "entities": summary.get("entities", 0),
            "relationships": summary.get("relationships", 0),
            "message": summary.get("message"),
            "error": summary.get("error"),
        }


class RepositoryAnalysisWorker(Worker):
    """Analyze a repository's structure from the filesystem."""

    job_type = "analyze_repository"

    async def run(self, payload: dict) -> dict:
        from engine.repository_analyzer import analyze_repository

        repo_path = payload["repo_path"]
        workspace_id = payload.get("workspace_id")

        # Filesystem walking is synchronous; keep the loop responsive.
        analysis = await asyncio.to_thread(
            analyze_repository, repo_path, workspace_id,
        )
        return {
            "repo_path": analysis["repo_path"],
            "file_count": analysis["file_count"],
            "line_count": analysis["line_count"],
            "languages": {
                lang: {"file_count": v["file_count"], "line_count": v["line_count"]}
                for lang, v in analysis["languages"].items()
            },
        }
