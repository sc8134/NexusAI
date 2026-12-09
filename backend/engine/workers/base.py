"""
Worker pool: deterministic background execution with persisted job state.

Design:
- submit() inserts a JobRecord (status=queued) and pushes its ID.
- N asyncio tasks pull IDs, mark running, execute the matching Worker,
  and persist completed/failed with retry + linear backoff.
- Never call db.commit() inside get_db_context — the context manager
  commits on exit.
"""
import asyncio
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from core.config import settings
from core.database import get_db_context
from core.logging import get_logger
from models.job import JobRecord, EngineJobStatus

logger = get_logger(__name__)


class Worker(ABC):
    """One deterministic job type. No external LLM calls."""

    job_type: str = ""

    @abstractmethod
    async def run(self, payload: dict) -> dict:
        raise NotImplementedError


class WorkerPool:
    """Runs registered workers over a persisted job queue."""

    def __init__(
        self,
        concurrency: Optional[int] = None,
        poll_interval: float = 1.0,
        retry_backoff_s: Optional[int] = None,
    ):
        self.concurrency = concurrency or settings.WORKER_CONCURRENCY
        self._workers: dict[str, Worker] = {}
        self._queue: asyncio.Queue = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self.last_error: Optional[str] = None
        self._poll_interval = poll_interval
        # None = use settings at runtime; 0 = no sleep (tests)
        self._retry_backoff_s = retry_backoff_s

    # -- registration -------------------------------------------------------

    def register(self, worker: Worker) -> None:
        if not worker.job_type:
            raise ValueError(f"{type(worker).__name__} has no job_type")
        self._workers[worker.job_type] = worker

    # -- submission ---------------------------------------------------------

    async def submit(
        self,
        job_type: str,
        payload: dict,
        workspace_id: Optional[UUID] = None,
        max_retries: int = 3,
    ) -> str:
        """Persist a queued job and wake the pool. Returns the job ID."""
        if job_type not in self._workers:
            raise ValueError(f"No worker registered for job type {job_type!r}")

        async with get_db_context() as db:
            record = JobRecord(
                type=job_type,
                payload=payload,
                workspace_id=workspace_id,
                max_retries=max_retries,
            )
            db.add(record)
            await db.flush()      # assigns UUID without closing the txn
            job_id = str(record.id)
            # context-manager commits on exit

        await self._queue.put(job_id)
        logger.info("job_submitted job_id=%s job_type=%s", job_id, job_type)
        return job_id

    # -- lifecycle ----------------------------------------------------------

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        await self._recover_orphans()
        for i in range(self.concurrency):
            self._tasks.append(
                asyncio.create_task(
                    self._worker_loop(i), name=f"engine-worker-{i}"
                )
            )
        logger.info(
            "worker_pool_started workers=%s job_types=%s",
            self.concurrency, sorted(self._workers),
        )

    async def stop(self) -> None:
        self._running = False
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        logger.info("worker_pool_stopped")

    async def _recover_orphans(self) -> None:
        """Re-queue jobs left RUNNING by a previous process crash."""
        try:
            async with get_db_context() as db:
                from sqlalchemy import select, update
                result = await db.execute(
                    select(JobRecord.id).where(
                        JobRecord.status == EngineJobStatus.RUNNING.value
                    )
                )
                orphan_ids = [str(row[0]) for row in result.all()]
                if orphan_ids:
                    await db.execute(
                        update(JobRecord)
                        .where(JobRecord.id.in_(orphan_ids))
                        .values(status=EngineJobStatus.QUEUED.value)
                    )
                    # context-manager commits on exit
                    for job_id in orphan_ids:
                        await self._queue.put(job_id)
                    logger.info("orphan_jobs_requeued count=%s", len(orphan_ids))
        except Exception as exc:
            logger.warning("orphan_recovery_failed: %s", exc)

    # -- execution ----------------------------------------------------------

    async def _worker_loop(self, index: int) -> None:
        while self._running:
            try:
                job_id = await asyncio.wait_for(
                    self._queue.get(), timeout=self._poll_interval
                )
            except asyncio.TimeoutError:
                continue
            try:
                await self._execute(job_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("worker_loop_error worker=%s error=%s", index, exc)

    async def _execute(self, job_id: str) -> None:
        from sqlalchemy import select

        # --- load and mark running ---
        payload = None
        job_type = None

        async with get_db_context() as db:
            record = (await db.execute(
                select(JobRecord).where(JobRecord.id == UUID(job_id))
            )).scalar_one_or_none()
            if record is None:
                logger.warning("job_record_missing job_id=%s", job_id)
                return

            worker = self._workers.get(record.type)
            if worker is None:
                record.status = EngineJobStatus.FAILED.value
                record.error = f"No worker for type {record.type!r}"
                record.completed_at = datetime.now(timezone.utc)
                return  # context-manager commits

            record.status = EngineJobStatus.RUNNING.value
            record.started_at = datetime.now(timezone.utc)
            payload = record.payload or {}
            job_type = record.type
            # context-manager commits on exit

        # --- run outside the session ---
        try:
            result = await worker.run(payload)
        except Exception as exc:
            # Determine retry vs fail
            async with get_db_context() as db:
                record = (await db.execute(
                    select(JobRecord).where(JobRecord.id == UUID(job_id))
                )).scalar_one_or_none()
                if record is None:
                    return
                if record.retries < record.max_retries:
                    record.retries += 1
                    record.status = EngineJobStatus.RETRYING.value
                    record.error = str(exc)[:2000]
                    # context-manager commits on exit
                    will_retry = True
                else:
                    record.status = EngineJobStatus.FAILED.value
                    record.error = str(exc)[:2000]
                    record.completed_at = datetime.now(timezone.utc)
                    logger.error("job_failed job_id=%s job_type=%s error=%s",
                                 job_id, job_type, str(exc)[:200])
                    will_retry = False

            if will_retry:
                backoff_base = (
                    self._retry_backoff_s
                    if self._retry_backoff_s is not None
                    else settings.WORKER_RETRY_BACKOFF_S
                )
                backoff = backoff_base * record.retries
                logger.warning("job_retrying job_id=%s attempt=%s backoff_s=%s",
                               job_id, record.retries, backoff)
                if backoff > 0:
                    await asyncio.sleep(backoff)
                await self._queue.put(job_id)
            return

        # --- mark completed ---
        async with get_db_context() as db:
            record = (await db.execute(
                select(JobRecord).where(JobRecord.id == UUID(job_id))
            )).scalar_one_or_none()
            if record is None:
                return
            record.status = EngineJobStatus.COMPLETED.value
            record.result = result
            record.error = None
            record.completed_at = datetime.now(timezone.utc)
            # context-manager commits on exit

        logger.info("job_completed job_id=%s job_type=%s", job_id, job_type)

    # -- inspection ---------------------------------------------------------

    def queue_depth(self) -> int:
        return self._queue.qsize()

    def job_types(self) -> list[str]:
        return sorted(self._workers)

    def is_running(self) -> bool:
        return self._running


# Singleton instance
_worker_pool: Optional[WorkerPool] = None


def get_worker_pool() -> WorkerPool:
    """Get or create the global worker pool with default workers registered."""
    global _worker_pool
    if _worker_pool is None:
        from engine.workers.document_jobs import (
            DocumentProcessingWorker,
            GraphBuildWorker,
            RepositoryAnalysisWorker,
        )
        pool = WorkerPool()
        pool.register(DocumentProcessingWorker())
        pool.register(GraphBuildWorker())
        pool.register(RepositoryAnalysisWorker())
        _worker_pool = pool
    return _worker_pool
