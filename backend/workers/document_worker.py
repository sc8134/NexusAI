"""
Document processing worker for ARQ background jobs.

Handles async document processing with progress tracking.
"""
import asyncio
import logging
from typing import Any
from uuid import UUID

import arq
from arq import Retry

from core.config import settings
from core.database import init_db
from core.logging import get_logger, setup_logging
from models.document import Document, DocumentStatus
from services.document_processor import get_document_processor, ProcessingStage
from workers.job_registry import JobRegistry, JobType, JobStatus, get_job_registry

# Setup logging for worker
setup_logging()
logger = get_logger(__name__)

# Global document processor (initialized on startup)
_document_processor = None


async def startup(ctx: dict[str, Any]):
    """Worker startup - initialize connections."""
    global _document_processor
    
    # Initialize database
    await init_db()
    
    # Initialize document processor
    _document_processor = get_document_processor()
    
    # Register job handlers
    registry = get_job_registry()
    registry.register_handler(JobType.PROCESS_DOCUMENT, process_document_job)
    registry.register_handler(JobType.REPROCESS_DOCUMENT, reprocess_document_job)
    registry.register_handler(JobType.DELETE_DOCUMENT, delete_document_job)
    registry.register_handler(JobType.BULK_PROCESS, bulk_process_job)
    registry.register_handler(JobType.HEALTH_CHECK, health_check_job)
    
    logger.info("worker_started", worker_id=ctx.get("worker_id"))


async def shutdown(ctx: dict[str, Any]):
    """Worker shutdown - cleanup connections."""
    registry = get_job_registry()
    await registry.close()
    logger.info("worker_shutdown", worker_id=ctx.get("worker_id"))


async def process_document_job(
    ctx: dict[str, Any],
    document_id: str,
    workspace_id: str,
) -> dict[str, Any]:
    """
    ARQ job handler for document processing.
    
    Args:
        ctx: ARQ job context
        document_id: Document UUID
        workspace_id: Workspace UUID
        
    Returns:
        Job result dictionary
    """
    job_id = ctx.get("job_id", "unknown")
    doc_uuid = UUID(document_id)
    ws_uuid = UUID(workspace_id)
    
    logger.info("job_started", job_id=job_id, job_type="process_document", document_id=document_id)
    
    # Update job status
    registry = get_job_registry()
    registry.update_job_status(job_id, JobStatus.RUNNING)
    
    try:
        # Process with progress tracking
        async def progress_callback(progress):
            # Update job with progress
            registry.update_job_status(
                job_id,
                JobStatus.RUNNING,
                result={
                    "stage": progress.stage.value,
                    "progress": progress.progress,
                    "message": progress.message,
                    "chunks_processed": progress.chunks_processed,
                    "total_chunks": progress.total_chunks,
                }
            )
        
        result = await _document_processor.process_document(
            document_id=doc_uuid,
            workspace_id=ws_uuid,
            progress_callback=progress_callback,
        )
        
        if result.success:
            registry.update_job_status(job_id, JobStatus.COMPLETED, result={
                "chunk_count": result.chunk_count,
                "total_tokens": result.total_tokens,
                "processing_time_ms": result.processing_time_ms,
            })
            logger.info(
                "job_completed",
                job_id=job_id,
                document_id=document_id,
                chunks=result.chunk_count,
                time_ms=result.processing_time_ms,
            )
            return {
                "success": True,
                "document_id": document_id,
                "chunk_count": result.chunk_count,
                "total_tokens": result.total_tokens,
                "processing_time_ms": result.processing_time_ms,
            }
        else:
            # Mark document as failed
            from core.database import get_db_context
            from sqlalchemy import update
            async with get_db_context() as session:
                await session.execute(
                    update(Document)
                    .where(Document.id == doc_uuid)
                    .values(
                        status=DocumentStatus.FAILED,
                        error_message=result.error,
                    )
                )
                await session.commit()
            
            registry.update_job_status(job_id, JobStatus.FAILED, error=result.error)
            logger.error(
                "job_failed",
                job_id=job_id,
                document_id=document_id,
                error=result.error,
            )
            return {
                "success": False,
                "document_id": document_id,
                "error": result.error,
                "stage": result.stage.value,
            }
            
    except Exception as e:
        logger.exception("job_exception", job_id=job_id, document_id=document_id, error=str(e))
        
        # Mark document as failed
        try:
            from core.database import get_db_context
            from sqlalchemy import update
            async with get_db_context() as session:
                await session.execute(
                    update(Document)
                    .where(Document.id == doc_uuid)
                    .values(
                        status=DocumentStatus.FAILED,
                        error_message=str(e),
                    )
                )
                await session.commit()
        except Exception as db_error:
            logger.error("failed_to_update_document_status", error=str(db_error))
        
        registry.update_job_status(job_id, JobStatus.FAILED, error=str(e))
        
        # Retry logic
        job = registry.get_job(job_id)
        if job and job.retry_count < job.max_retries:
            job.retry_count += 1
            registry.update_job_status(job_id, JobStatus.RETRYING)
            logger.info("job_retrying", job_id=job_id, attempt=job.retry_count)
            raise Retry(defer=5 * job.retry_count)  # Exponential backoff
        
        return {
            "success": False,
            "document_id": document_id,
            "error": str(e),
        }


async def reprocess_document_job(
    ctx: dict[str, Any],
    document_id: str,
    workspace_id: str,
) -> dict[str, Any]:
    """ARQ job handler for document reprocessing."""
    job_id = ctx.get("job_id", "unknown")
    doc_uuid = UUID(document_id)
    ws_uuid = UUID(workspace_id)
    
    logger.info("job_started", job_id=job_id, job_type="reprocess_document", document_id=document_id)
    
    registry = get_job_registry()
    registry.update_job_status(job_id, JobStatus.RUNNING)
    
    try:
        result = await _document_processor.reprocess_document(doc_uuid, ws_uuid)
        
        if result.success:
            registry.update_job_status(job_id, JobStatus.COMPLETED, result={
                "chunk_count": result.chunk_count,
                "total_tokens": result.total_tokens,
            })
            return {"success": True, "chunk_count": result.chunk_count}
        else:
            registry.update_job_status(job_id, JobStatus.FAILED, error=result.error)
            return {"success": False, "error": result.error}
            
    except Exception as e:
        logger.exception("reprocess_job_failed", job_id=job_id, error=str(e))
        registry.update_job_status(job_id, JobStatus.FAILED, error=str(e))
        raise


async def delete_document_job(
    ctx: dict[str, Any],
    document_id: str,
) -> dict[str, Any]:
    """ARQ job handler for document chunk deletion."""
    job_id = ctx.get("job_id", "unknown")
    doc_uuid = UUID(document_id)
    
    logger.info("job_started", job_id=job_id, job_type="delete_document", document_id=document_id)
    
    registry = get_job_registry()
    registry.update_job_status(job_id, JobStatus.RUNNING)
    
    try:
        deleted_count = await _document_processor.delete_document_chunks(doc_uuid)
        
        registry.update_job_status(job_id, JobStatus.COMPLETED, result={
            "deleted_chunks": deleted_count,
        })
        return {"success": True, "deleted_chunks": deleted_count}
        
    except Exception as e:
        logger.exception("delete_job_failed", job_id=job_id, error=str(e))
        registry.update_job_status(job_id, JobStatus.FAILED, error=str(e))
        raise


async def bulk_process_job(
    ctx: dict[str, Any],
    document_ids: list[str],
    workspace_id: str,
) -> dict[str, Any]:
    """ARQ job handler for bulk document processing."""
    job_id = ctx.get("job_id", "unknown")
    ws_uuid = UUID(workspace_id)
    doc_uuids = [UUID(d) for d in document_ids]
    
    logger.info("job_started", job_id=job_id, job_type="bulk_process", count=len(doc_uuids))
    
    registry = get_job_registry()
    registry.update_job_status(job_id, JobStatus.RUNNING)
    
    results = []
    for i, doc_id in enumerate(doc_uuids):
        try:
            result = await _document_processor.process_document(doc_id, ws_uuid)
            results.append({
                "document_id": str(doc_id),
                "success": result.success,
                "chunk_count": result.chunk_count if result.success else 0,
                "error": result.error,
            })
        except Exception as e:
            results.append({
                "document_id": str(doc_id),
                "success": False,
                "error": str(e),
            })
        
        # Update progress
        registry.update_job_status(
            job_id,
            JobStatus.RUNNING,
            result={
                "processed": i + 1,
                "total": len(doc_uuids),
                "results": results,
            }
        )
    
    success_count = sum(1 for r in results if r["success"])
    
    registry.update_job_status(job_id, JobStatus.COMPLETED, result={
        "total": len(doc_uuids),
        "successful": success_count,
        "failed": len(doc_uuids) - success_count,
        "results": results,
    })
    
    return {
        "success": True,
        "total": len(doc_uuids),
        "successful": success_count,
        "results": results,
    }


async def health_check_job(ctx: dict[str, Any]) -> dict[str, Any]:
    """ARQ job handler for worker health check."""
    from services.embeddings import get_embedding_service
    
    embedding_service = get_embedding_service()
    health = await embedding_service.health_check()
    
    return {
        "status": "healthy",
        "worker_id": ctx.get("worker_id"),
        "embedding_providers": health,
    }


class DocumentWorker:
    """
    High-level interface for enqueueing document processing jobs.
    """
    
    def __init__(self):
        self.registry = get_job_registry()
    
    async def process_document(self, document_id: UUID, workspace_id: UUID) -> str:
        """Enqueue a document for processing."""
        return await self.registry.enqueue_document_processing(document_id, workspace_id)
    
    async def reprocess_document(self, document_id: UUID, workspace_id: UUID) -> str:
        """Enqueue a document for reprocessing."""
        return await self.registry.enqueue_job(
            JobType.REPROCESS_DOCUMENT,
            {"document_id": str(document_id), "workspace_id": str(workspace_id)},
        )
    
    async def delete_document_chunks(self, document_id: UUID) -> str:
        """Enqueue document chunk deletion."""
        return await self.registry.enqueue_job(
            JobType.DELETE_DOCUMENT,
            {"document_id": str(document_id)},
        )
    
    async def bulk_process(self, document_ids: list[UUID], workspace_id: UUID) -> str:
        """Enqueue multiple documents for processing."""
        return await self.registry.enqueue_bulk_processing(document_ids, workspace_id)
    
    async def get_job_status(self, job_id: str) -> dict[str, Any] | None:
        """Get job status."""
        job = self.registry.get_job(job_id)
        if not job:
            return None
        return {
            "id": job.id,
            "type": job.type.value,
            "status": job.status.value,
            "created_at": job.created_at.isoformat(),
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            "error": job.error,
            "result": job.result,
            "retry_count": job.retry_count,
        }


# Singleton instance
_document_worker: DocumentWorker | None = None


def get_document_worker() -> DocumentWorker:
    """Get or create the global document worker instance."""
    global _document_worker
    if _document_worker is None:
        _document_worker = DocumentWorker()
    return _document_worker


# ARQ Worker class for running the worker
class ArqWorker:
    """ARQ worker runner."""
    
    def __init__(self):
        self.worker: arq.Worker | None = None
    
    async def run(self):
        """Run the ARQ worker."""
        from workers.job_registry import WorkerSettings
        
        # Import job functions to register them
        from workers.document_worker import (
            process_document_job,
            reprocess_document_job,
            delete_document_job,
            bulk_process_job,
            health_check_job,
        )
        
        WorkerSettings.functions = [
            process_document_job,
            reprocess_document_job,
            delete_document_job,
            bulk_process_job,
            health_check_job,
        ]
        
        self.worker = arq.Worker(
            functions=WorkerSettings.functions,
            redis_settings=WorkerSettings.redis_settings,
            max_jobs=WorkerSettings.max_jobs,
            job_timeout=WorkerSettings.job_timeout,
            keep_result=WorkerSettings.keep_result,
            health_check_interval=WorkerSettings.health_check_interval,
            queue_name=WorkerSettings.queue_name,
            on_startup=startup,
            on_shutdown=shutdown,
        )
        
        await self.worker.async_run()
    
    async def stop(self):
        """Stop the worker."""
        if self.worker:
            await self.worker.close()


async def run_worker():
    """Entry point for running the worker."""
    worker = ArqWorker()
    try:
        await worker.run()
    except KeyboardInterrupt:
        await worker.stop()


if __name__ == "__main__":
    asyncio.run(run_worker())