"""
Document processing orchestrator.

Coordinates the full pipeline: parse -> chunk -> embed -> store.
Designed for background worker execution.
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from uuid import UUID

from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.database import get_db_context
from core.exceptions import FileProcessingError
from core.logging import get_logger
from models.document import Document, DocumentStatus
from models.chunk import Chunk
from engine.document_parser import get_document_parser, ParsedDocument
from engine.chunker import get_text_chunker, TextChunker, ChunkingStrategy, ChunkConfig
from engine.embeddings import get_embedding_service, EmbeddingService
from engine.vector_search import get_vector_search_service

logger = get_logger(__name__)


class ProcessingStage(str, Enum):
    """Document processing stages."""
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    STORING = "storing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ProcessingProgress:
    """Progress tracking for document processing."""
    document_id: UUID
    stage: ProcessingStage = ProcessingStage.PARSING
    progress: int = 0  # 0-100
    message: str = ""
    chunks_processed: int = 0
    total_chunks: int = 0
    error: Optional[str] = None
    started_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


@dataclass
class ProcessingResult:
    """Result of document processing."""
    document_id: UUID
    success: bool
    chunk_count: int = 0
    total_tokens: int = 0
    processing_time_ms: float = 0.0
    error: Optional[str] = None
    stage: ProcessingStage = ProcessingStage.COMPLETED


class DocumentProcessor:
    """
    Orchestrates the full document processing pipeline.
    
    Pipeline stages:
    1. Parse document (extract text)
    2. Chunk text (semantic/recursive)
    3. Generate embeddings
    4. Store chunks with vectors
    5. Update document status
    """
    
    def __init__(
        self,
        chunker: Optional[TextChunker] = None,
        embedding_service: Optional[EmbeddingService] = None,
        chunk_config: Optional[ChunkConfig] = None,
        enable_embeddings: Optional[bool] = None,
    ):
        self.document_parser = get_document_parser()
        self.chunker = chunker or get_text_chunker(chunk_config)
        self.embedding_service = embedding_service or get_embedding_service()
        self.chunk_config = chunk_config or ChunkConfig()
        self.enable_embeddings = (
            settings.OLLAMA_EMBEDDINGS_ENABLED
            if enable_embeddings is None
            else enable_embeddings
        )
    
    async def process_document(
        self,
        document_id: UUID,
        workspace_id: UUID,
        progress_callback: Optional[callable] = None,
    ) -> ProcessingResult:
        """
        Process a single document through the full pipeline.
        
        Args:
            document_id: Document to process
            workspace_id: Workspace ID (for verification)
            progress_callback: Optional async callback for progress updates
            
        Returns:
            ProcessingResult with outcome
        """
        start_time = time.perf_counter()
        progress = ProcessingProgress(document_id=document_id)
        
        async def update_progress(stage: ProcessingStage, progress_pct: int, message: str = "", **kwargs):
            progress.stage = stage
            progress.progress = progress_pct
            progress.message = message
            progress.updated_at = time.time()
            for k, v in kwargs.items():
                setattr(progress, k, v)
            if progress_callback:
                import dataclasses
                await progress_callback(dataclasses.replace(progress))
        
        try:
            # Stage 1: Parse
            await update_progress(ProcessingStage.PARSING, 10, "Parsing document...")
            parsed_doc = await self._parse_document(document_id, workspace_id)
            
            # Stage 2: Chunk
            await update_progress(ProcessingStage.CHUNKING, 30, "Chunking text...")
            chunks = await self._chunk_document(parsed_doc, document_id, workspace_id)
            
            if not chunks:
                raise FileProcessingError("No chunks generated from document")
            
            await update_progress(
                ProcessingStage.CHUNKING, 40, 
                f"Generated {len(chunks)} chunks", 
                total_chunks=len(chunks)
            )
            
            # Stage 3: Embeddings are optional; native retrieval uses stored text.
            stage_message = (
                "Generating embeddings..."
                if self.enable_embeddings
                else "Skipping optional embeddings; native retrieval remains enabled."
            )
            await update_progress(ProcessingStage.EMBEDDING, 50, stage_message)
            if not self.enable_embeddings:
                logger.info("embedding_disabled_using_native_retrieval id=%s", document_id)
                embedded_chunks = chunks  # store without embeddings
            else:
                try:
                    embedded_chunks = await self._embed_chunks(chunks, update_progress)
                except Exception as embed_exc:
                    logger.warning("embedding_skipped: %s — storing chunks without embeddings", embed_exc)
                    embedded_chunks = chunks  # store without embeddings
            
            # Stage 4: Store
            await update_progress(ProcessingStage.STORING, 80, "Storing chunks...")
            stored_count = await self._store_chunks(document_id, workspace_id, embedded_chunks)
            
            # Stage 5: Complete
            await update_progress(ProcessingStage.COMPLETED, 100, "Processing complete")
            
            processing_time = (time.perf_counter() - start_time) * 1000
            
            return ProcessingResult(
                document_id=document_id,
                success=True,
                chunk_count=stored_count,
                total_tokens=sum(c.token_count for c in embedded_chunks),
                processing_time_ms=processing_time,
                stage=ProcessingStage.COMPLETED,
            )
            
        except Exception as e:
            failed_stage = progress.stage
            logger.error("document_processing_failed id=%s error=%s stage=%s", document_id, e, failed_stage.value)

            await update_progress(
                ProcessingStage.FAILED, 
                0, 
                f"Processing failed: {str(e)}", 
                error=str(e)
            )

            # Persist the failure so the document does not stay PENDING forever
            await self._mark_document_failed(document_id, str(e))

            processing_time = (time.perf_counter() - start_time) * 1000
            
            return ProcessingResult(
                document_id=document_id,
                success=False,
                processing_time_ms=processing_time,
                error=str(e),
                stage=ProcessingStage.FAILED,
            )

    async def _mark_document_failed(self, document_id: UUID, error: str) -> None:
        """Write FAILED status and error to the document row. Never raises."""
        try:
            from datetime import datetime, timezone

            async with get_db_context() as session:
                await session.execute(
                    update(Document)
                    .where(Document.id == document_id)
                    .values(
                        status=DocumentStatus.FAILED,
                        error_message=error[:1000],
                        processed_at=datetime.now(timezone.utc),
                    )
                )
                await session.commit()
        except Exception as db_error:
            logger.error("mark_document_failed_db_error id=%s error=%s", document_id, db_error)
    
    async def _parse_document(self, document_id: UUID, workspace_id: UUID) -> ParsedDocument:
        """Parse document and extract text."""
        async with get_db_context() as session:
            # Get document record
            result = await session.execute(
                select(Document).where(Document.id == document_id)
            )
            document = result.scalar_one_or_none()
            
            if not document:
                raise FileProcessingError(f"Document {document_id} not found")
            
            if str(document.workspace_id) != str(workspace_id):
                raise FileProcessingError("Document workspace mismatch")
            
            # Parse file (resolve and contain within the storage root — no traversal)
            from pathlib import Path
            from services.file_storage import _storage_root
            storage_root = _storage_root().resolve()
            file_path = (storage_root / document.storage_path).resolve()
            if not file_path.is_relative_to(storage_root):
                raise FileProcessingError(f"Invalid storage path: {document.storage_path}")
            
            if not file_path.exists():
                raise FileProcessingError(f"File not found: {file_path}")
            
            parsed = self.document_parser.parse(file_path, document.mime_type)
            
            # Update document with parsed metadata
            document.metadata_ = {
                **(document.metadata_ or {}),
                "parsed_metadata": parsed.metadata,
                "word_count": parsed.word_count,
                "page_count": parsed.page_count,
            }
            await session.commit()
            
            logger.info("document_parsed id=%s words=%s pages=%s", document_id, parsed.word_count, parsed.page_count)
            
            return parsed
    
    async def _chunk_document(
        self, 
        parsed_doc: ParsedDocument, 
        document_id: UUID, 
        workspace_id: UUID
    ) -> list:
        """Chunk the parsed document text."""
        # Prepare metadata for chunks
        chunk_metadata = {
            "document_id": str(document_id),
            "workspace_id": str(workspace_id),
            "source_metadata": parsed_doc.metadata,
        }
        
        # Use recursive chunking by default
        chunks = self.chunker.chunk(
            parsed_doc.content,
            strategy=ChunkingStrategy.RECURSIVE,
            metadata=chunk_metadata,
        )
        
        logger.info("document_chunked id=%s chunks=%s tokens=%s", document_id, len(chunks), sum(c.token_count for c in chunks))
        
        return chunks
    
    async def _embed_chunks(
        self, 
        chunks: list, 
        progress_callback: Optional[callable] = None
    ) -> list:
        """Generate embeddings for all chunks."""
        if not chunks:
            return []
        
        # Extract texts
        texts = [chunk.content for chunk in chunks]
        
        # Generate embeddings in batches
        batch_size = 32
        embedded_chunks = []
        
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i:i + batch_size]
            batch_chunks = chunks[i:i + batch_size]
            
            try:
                result = await self.embedding_service.embed(batch_texts)
                
                # Attach embeddings to chunks
                for chunk, embedding in zip(batch_chunks, result.embeddings):
                    chunk.embedding = embedding
                    embedded_chunks.append(chunk)
                
                if progress_callback:
                    await progress_callback(
                        ProcessingStage.EMBEDDING,
                        50 + int((i + len(batch_texts)) / len(texts) * 30),
                        f"Embedded {min(i + batch_size, len(texts))}/{len(texts)} chunks",
                        chunks_processed=len(embedded_chunks),
                    )
                    
            except Exception as e:
                logger.error("chunk_embedding_failed batch=%s size=%s error=%s", i, len(batch_texts), e)
                raise FileProcessingError(f"Failed to embed chunks: {str(e)}")
        
        logger.info("chunks_embedded count=%s", len(embedded_chunks))
        
        return embedded_chunks
    
    async def _store_chunks(
        self, 
        document_id: UUID, 
        workspace_id: UUID, 
        chunks: list
    ) -> int:
        """Store chunks with embeddings in database."""
        async with get_db_context() as session:
            # Delete existing chunks for this document (in case of reprocessing)
            await session.execute(
                Chunk.__table__.delete().where(Chunk.document_id == document_id)
            )
            
            # Insert new chunks
            chunk_records = []
            for chunk in chunks:
                record = Chunk(
                    document_id=str(document_id),
                    workspace_id=str(workspace_id),
                    content=chunk.content,
                    chunk_index=chunk.chunk_index,
                    token_count=chunk.token_count,
                    embedding=getattr(chunk, "embedding", None),
                    metadata_=chunk.metadata,
                )
                chunk_records.append(record)
            
            session.add_all(chunk_records)
            await session.commit()
            
            # Update document status
            from datetime import datetime, timezone
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status=DocumentStatus.INDEXED,
                    chunk_count=len(chunk_records),
                    processed_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

        logger.info("chunks_stored id=%s count=%s", document_id, len(chunk_records))
        return len(chunk_records)
    
    async def reprocess_document(self, document_id: UUID, workspace_id: UUID) -> ProcessingResult:
        """Reprocess a document (reset status and process again)."""
        async with get_db_context() as session:
            # Reset document status
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status=DocumentStatus.PENDING,
                    error_message=None,
                    chunk_count=0,
                    processed_at=None,
                )
            )
            await session.commit()
        
        return await self.process_document(document_id, workspace_id, progress_callback=None)
    
    async def delete_document_chunks(self, document_id: UUID) -> int:
        """Delete all chunks for a document."""
        async with get_db_context() as session:
            result = await session.execute(
                Chunk.__table__.delete().where(Chunk.document_id == document_id)
            )
            await session.commit()
            return result.rowcount


# Singleton instance
_document_processor: Optional[DocumentProcessor] = None


def get_document_processor(
    chunker: Optional[TextChunker] = None,
    embedding_service: Optional[EmbeddingService] = None,
    chunk_config: Optional[ChunkConfig] = None,
) -> DocumentProcessor:
    """Get or create the global document processor instance."""
    global _document_processor
    if _document_processor is None:
        _document_processor = DocumentProcessor(chunker, embedding_service, chunk_config)
    return _document_processor
