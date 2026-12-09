"""
Deterministic engine workers.

In-process worker pool with job persistence, retries and backoff.
Redis/ARQ stays available separately; this pool needs no external broker,
which keeps the local-first guarantee (SQLite + Ollama, nothing else).
"""
from engine.workers.base import Worker, WorkerPool, get_worker_pool
from engine.workers.document_jobs import (
    DocumentProcessingWorker,
    GraphBuildWorker,
    RepositoryAnalysisWorker,
)

__all__ = [
    "Worker",
    "WorkerPool",
    "get_worker_pool",
    "DocumentProcessingWorker",
    "GraphBuildWorker",
    "RepositoryAnalysisWorker",
]
