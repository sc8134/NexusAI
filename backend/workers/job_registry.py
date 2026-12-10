"""
Job registry for ARQ worker.

Defines job types, serialization, and worker configuration.
"""
import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Optional
from uuid import UUID

import arq
from arq import create_pool
from arq.connections import RedisSettings

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


class JobType(str, Enum):
    """Types of background jobs."""
    PROCESS_DOCUMENT = "process_document"
    REPROCESS_DOCUMENT = "reprocess_document"
    DELETE_DOCUMENT = "delete_document"
    BULK_PROCESS = "bulk_process"
    CREATE_EMBEDDINGS = "create_embeddings"
    HEALTH_CHECK = "health_check"


class JobStatus(str, Enum):
    """Job execution status."""
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class Job:
    """Job definition."""
    id: str
    type: JobType
    payload: dict
    status: JobStatus = JobStatus.QUEUED
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None
    result: Optional[dict] = None
    retry_count: int = 0
    max_retries: int = 3


class JobRegistry:
    """
    Registry for background jobs with ARQ integration.
    
    Manages job definitions, enqueuing, and worker functions.
    """
    
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._handlers: dict[JobType, Callable] = {}
        self._redis_pool: Optional[arq.ArqRedis] = None
        self._register_default_handlers()
    
    def _register_default_handlers(self):
        """Register default job handlers."""
        # Handlers will be registered by the worker module
        pass
    
    def register_handler(self, job_type: JobType, handler: Callable):
        """Register a handler for a job type."""
        self._handlers[job_type] = handler
        logger.info("job_handler_registered job_type=%s", job_type.value)
    
    def get_handler(self, job_type: JobType) -> Optional[Callable]:
        """Get handler for job type."""
        return self._handlers.get(job_type)
    
    async def get_redis_pool(self) -> arq.ArqRedis:
        """Get or create Redis connection pool."""
        if self._redis_pool is None:
            self._redis_pool = await create_pool(
                RedisSettings(
                    host=settings.REDIS_URL.split("://")[1].split(":")[0] if "://" in settings.REDIS_URL else "localhost",
                    port=int(settings.REDIS_URL.split(":")[-1].split("/")[0]) if ":" in settings.REDIS_URL else 6379,
                    database=int(settings.REDIS_URL.split("/")[-1]) if "/" in settings.REDIS_URL else 0,
                )
            )
        return self._redis_pool
    
    async def enqueue_job(
        self,
        job_type: JobType,
        payload: dict,
        job_id: Optional[str] = None,
        max_retries: int = 3,
        defer_until: Optional[datetime] = None,
    ) -> str:
        """
        Enqueue a job for background processing.
        
        Args:
            job_type: Type of job to execute
            payload: Job payload data
            job_id: Optional custom job ID
            max_retries: Maximum retry attempts
            defer_until: Optional datetime to defer execution
            
        Returns:
            Job ID
        """
        import uuid
        job_id = job_id or str(uuid.uuid4())
        
        job = Job(
            id=job_id,
            type=job_type,
            payload=payload,
            max_retries=max_retries,
        )
        self._jobs[job_id] = job
        
        # Enqueue via ARQ
        redis = await self.get_redis_pool()
        await redis.enqueue_job(
            job_type.value,
            payload,
            _job_id=job_id,
            _defer_until=defer_until,
        )
        
        logger.info("job_enqueued job_id=%s job_type=%s", job_id, job_type.value)
        return job_id
    
    async def enqueue_document_processing(
        self,
        document_id: UUID,
        workspace_id: UUID,
        job_id: Optional[str] = None,
    ) -> str:
        """Enqueue document processing job."""
        return await self.enqueue_job(
            JobType.PROCESS_DOCUMENT,
            {
                "document_id": str(document_id),
                "workspace_id": str(workspace_id),
            },
            job_id=job_id,
        )
    
    async def enqueue_bulk_processing(
        self,
        document_ids: list[UUID],
        workspace_id: UUID,
        job_id: Optional[str] = None,
    ) -> str:
        """Enqueue bulk document processing job."""
        return await self.enqueue_job(
            JobType.BULK_PROCESS,
            {
                "document_ids": [str(d) for d in document_ids],
                "workspace_id": str(workspace_id),
            },
            job_id=job_id,
        )
    
    def get_job(self, job_id: str) -> Optional[Job]:
        """Get job by ID."""
        return self._jobs.get(job_id)
    
    def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        error: Optional[str] = None,
        result: Optional[dict] = None,
    ):
        """Update job status."""
        job = self._jobs.get(job_id)
        if job:
            job.status = status
            if status == JobStatus.RUNNING:
                job.started_at = datetime.now(timezone.utc)
            elif status in (JobStatus.COMPLETED, JobStatus.FAILED):
                job.completed_at = datetime.now(timezone.utc)
            if error:
                job.error = error
            if result:
                job.result = result
    
    async def close(self):
        """Close Redis connections."""
        if self._redis_pool:
            await self._redis_pool.close()
            self._redis_pool = None


# ARQ Worker Settings
class WorkerSettings:
    """ARQ worker configuration."""
    
    # Redis settings
    redis_settings = RedisSettings(
        host=settings.REDIS_URL.split("://")[1].split(":")[0] if "://" in settings.REDIS_URL else "localhost",
        port=int(settings.REDIS_URL.split(":")[-1].split("/")[0]) if ":" in settings.REDIS_URL else 6379,
        database=int(settings.REDIS_URL.split("/")[-1]) if "/" in settings.REDIS_URL else 0,
    )
    
    # Job functions (will be populated by worker module)
    functions: list = []
    
    # Worker settings
    max_jobs: int = 10
    job_timeout: int = 300  # 5 minutes
    keep_result: int = 86400  # 24 hours
    health_check_interval: int = 30
    
    # Queue settings
    queue_name: str = "arq:queue"
    
    # Cron jobs (optional)
    cron_jobs: list = []


# Singleton instance
_job_registry: Optional[JobRegistry] = None


def get_job_registry() -> JobRegistry:
    """Get or create the global job registry instance."""
    global _job_registry
    if _job_registry is None:
        _job_registry = JobRegistry()
    return _job_registry
