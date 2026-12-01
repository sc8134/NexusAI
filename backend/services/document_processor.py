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
from services.document_parser import get_document_parser, ParsedDocument
from services.chunker import get_text_chunker, TextChunker, ChunkingStrategy, ChunkConfig
from services.embeddings import get_embedding_service, EmbeddingService
from services.vector_search import get_vector_search_service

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
    ):
        self.document_parser = get_document_parser()
        self.chunker = chunker or get_text_chunker(chunk_config)
        self.embedding_service = embedding_service or get_embedding_service()
        self.chunk_config = chunk_config or ChunkConfig()
    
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
            
            # Stage 3: Embed
            await update_progress(ProcessingStage.EMBEDDING, 50, "Generating embeddings...")
            embedded_chunks = await self._embed_chunks(chunks, update_progress)
            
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
            logger.error(
                "document_processing_failed",
                document_id=str(document_id),
                error=str(e),
                stage=failed_stage.value,
            )
            
            await update_progress(
                ProcessingStage.FAILED, 
                0, 
                f"Processing failed: {str(e)}", 
                error=str(e)
            )
            
            processing_time = (time.perf_counter() - start_time) * 1000
            
            return ProcessingResult(
                document_id=document_id,
                success=False,
                processing_time_ms=processing_time,
                error=str(e),
                stage=ProcessingStage.FAILED,
            )
    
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
            
            if document.workspace_id != workspace_id:
                raise FileProcessingError("Document workspace mismatch")
            
            # Parse file
            from pathlib import Path
            file_path = Path(document.storage_path)
            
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
            
            logger.info(
                "document_parsed",
                document_id=str(document_id),
                word_count=parsed.word_count,
                page_count=parsed.page_count,
            )
            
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
        
        logger.info(
            "document_chunked",
            document_id=str(document_id),
            chunk_count=len(chunks),
            total_tokens=sum(c.token_count for c in chunks),
        )
        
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
                logger.error(
                    "chunk_embedding_failed",
                    batch_start=i,
                    batch_size=len(batch_texts),
                    error=str(e),
                )
                raise FileProcessingError(f"Failed to embed chunks: {str(e)}")
        
        logger.info(
            "chunks_embedded",
            chunk_count=len(embedded_chunks),
            dimensions=self.embedding_service.dimensions,
            model=self.embedding_service.model_name,
        )
        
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
                    document_id=document_id,
                    workspace_id=workspace_id,
                    content=chunk.content,
                    chunk_index=chunk.chunk_index,
                    token_count=chunk.token_count,
                    embedding=chunk.embedding,
                    metadata_=chunk.metadata,
                )
                chunk_records.append(record)
            
            session.add_all(chunk_records)
            await session.commit()
            
            # Update document status
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status=DocumentStatus.INDEXED,
                    chunk_count=len(chunk_records),
                    processed_at=func.now(),
                    metadata_=Document.metadata_.op("||")(
                        func.jsonb_build_object(
                            "embedding_model", self.embedding_service.model_name,
                            "embedding_dimensions", self.embedding_service.dimensions,
                            "chunking_strategy", self.chunk_config.strategy.value,
                            "chunk_size", self.chunk_config.chunk_size,
                            "chunk_overlap", self.chunk_config.chunk_overlap,
                        )
                    ),
                )
            )
            await session.commit()
            
            logger.info(
                "chunks_stored",
                document_id=str(document_id),
                count=len(chunk_records),
            )
            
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