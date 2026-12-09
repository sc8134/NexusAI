"""
Tests for document processor orchestrator.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from engine.document_processor import (
    get_document_processor,
    DocumentProcessor,
    ProcessingStage,
    ProcessingProgress,
    ProcessingResult,
)
from engine.document_parser import ParsedDocument
from engine.chunker import TextChunk, ChunkConfig, ChunkingStrategy
from models.document import Document, DocumentStatus

from pathlib import Path


@pytest.fixture(autouse=True)
def storage_root(tmp_path, monkeypatch):
    """Point _storage_root at a temp dir so containment checks pass with
    relative storage paths like 'uploads/test.pdf'."""
    import services.file_storage
    monkeypatch.setattr(services.file_storage, "_storage_root", lambda: tmp_path)



class TestDocumentProcessor:
    """Tests for document processor."""
    
    @pytest.fixture
    def mock_parser(self):
        """Mock document parser."""
        parser = MagicMock()
        parser.parse = MagicMock(return_value=ParsedDocument(
            content="Test document content. " * 50,
            metadata={"page_count": 1, "word_count": 100},
            page_count=1,
            word_count=100,
        ))
        return parser
    
    @pytest.fixture
    def mock_chunker(self):
        """Mock text chunker."""
        chunker = MagicMock()
        chunks = [
            TextChunk(
                content=f"Chunk {i} content. " * 10,
                chunk_index=i,
                token_count=50,
                start_char=i * 500,
                end_char=(i + 1) * 500,
                metadata={"document_id": "test"},
            )
            for i in range(3)
        ]
        chunker.chunk = MagicMock(return_value=chunks)
        return chunker
    
    @pytest.fixture
    def mock_embedding_service(self):
        """Mock embedding service."""
        service = AsyncMock()
        service.embed = AsyncMock(return_value=MagicMock(
            embeddings=[[0.1] * 768, [0.2] * 768, [0.3] * 768],
            model="nomic-embed-text",
            provider="ollama",
            token_count=150,
            latency_ms=100,
            dimensions=768,
        ))
        return service
    
    @pytest.fixture
    def processor(self, mock_parser, mock_chunker, mock_embedding_service):
        """Create document processor with mocks."""
        proc = DocumentProcessor(
            chunker=mock_chunker,
            embedding_service=mock_embedding_service,
            enable_embeddings=True,
        )
        # Wire in the mock parser so tests don't hit the real filesystem
        proc.document_parser = mock_parser
        return proc
    
    @pytest.mark.asyncio
    async def test_process_document_success(self, processor, mock_parser, mock_chunker, mock_embedding_service):
        """Test successful document processing."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        progress_updates = []
        
        async def progress_callback(progress):
            progress_updates.append(progress)
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_session.add_all = MagicMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            # Mock document retrieval
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/test.pdf",
                mime_type="application/pdf",
                status=DocumentStatus.PENDING,
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            # Mock file existence
            with patch("pathlib.Path.exists", return_value=True):
                result = await processor.process_document(
                    document_id=doc_id,
                    workspace_id=ws_id,
                    progress_callback=progress_callback,
                )
        
        assert result.success is True
        assert result.chunk_count == 3
        assert result.total_tokens == 150
        assert result.stage == ProcessingStage.COMPLETED
        assert result.error is None
        
        # Verify progress updates
        assert len(progress_updates) >= 4  # parsing, chunking, embedding, storing, completed
        stages = [p.stage for p in progress_updates]
        assert ProcessingStage.PARSING in stages
        assert ProcessingStage.CHUNKING in stages
        assert ProcessingStage.EMBEDDING in stages
        assert ProcessingStage.STORING in stages
        assert ProcessingStage.COMPLETED in stages

    @pytest.mark.asyncio
    async def test_process_document_skips_embeddings_when_native_mode_is_enabled(
        self, processor, mock_embedding_service
    ):
        processor.enable_embeddings = False
        doc_id = uuid4()
        ws_id = uuid4()
        mock_doc = Document(
            id=doc_id,
            workspace_id=ws_id,
            storage_path="uploads/test.pdf",
            mime_type="application/pdf",
            status=DocumentStatus.PENDING,
        )

        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_session.add_all = MagicMock()
            mock_session.execute = AsyncMock(
                return_value=MagicMock(
                    scalar_one_or_none=MagicMock(return_value=mock_doc)
                )
            )
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)

            with patch("pathlib.Path.exists", return_value=True):
                result = await processor.process_document(doc_id, ws_id)

        assert result.success is True
        assert result.chunk_count == 3
        mock_embedding_service.embed.assert_not_awaited()
    
    @pytest.mark.asyncio
    async def test_process_document_not_found(self, processor):
        """Test processing non-existent document."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
            )
            
            result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is False
        assert result.error is not None
        assert "not found" in result.error.lower()
        assert result.stage == ProcessingStage.FAILED

    @pytest.mark.asyncio
    async def test_process_document_failure_marks_document_failed(self, processor):
        """A failed pipeline must persist FAILED status on the document row."""
        doc_id = uuid4()
        ws_id = uuid4()

        mark_failed = AsyncMock()
        processor._mark_document_failed = mark_failed

        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None))
            )
            result = await processor.process_document(doc_id, ws_id)

        assert result.success is False
        mark_failed.assert_awaited_once()
        args = mark_failed.await_args.args
        assert args[0] == doc_id
        assert "not found" in str(args[1]).lower()
    
    @pytest.mark.asyncio
    async def test_process_document_workspace_mismatch(self, processor):
        """Test processing document with wrong workspace."""
        doc_id = uuid4()
        ws_id = uuid4()
        other_ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=other_ws_id,  # Different workspace
                storage_path="uploads/test.pdf",
                mime_type="application/pdf",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is False
        assert "workspace mismatch" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_process_document_file_not_found(self, processor, mock_parser):
        """Test processing when file doesn't exist."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/nonexistent.pdf",
                mime_type="application/pdf",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            with patch("pathlib.Path.exists", return_value=False):
                result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is False
        assert "not found" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_process_document_no_chunks(self, processor, mock_chunker):
        """Test processing document that produces no chunks."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        mock_chunker.chunk = MagicMock(return_value=[])
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/test.pdf",
                mime_type="application/pdf",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            with patch("pathlib.Path.exists", return_value=True):
                result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is False
        assert "no chunks" in result.error.lower()
    
    @pytest.mark.asyncio
    async def test_process_document_embedding_failure_degrades_to_chunk_storage(
        self, processor, mock_embedding_service
    ):
        """Store text chunks without vectors when the optional embedding service is unavailable."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        mock_embedding_service.embed = AsyncMock(
            side_effect=Exception("Embedding service unavailable")
        )
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_session.add_all = MagicMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/test.pdf",
                mime_type="application/pdf",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            with patch("pathlib.Path.exists", return_value=True):
                result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is True
        assert result.chunk_count == 3
        assert result.error is None
        assert result.stage == ProcessingStage.COMPLETED
        stored_chunks = mock_session.add_all.call_args.args[0]
        assert all(chunk.embedding is None for chunk in stored_chunks)
    
    @pytest.mark.asyncio
    async def test_reprocess_document(self, processor):
        """Test document reprocessing."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            # Mock reset status
            mock_session.execute = AsyncMock()
            
            # Mock process_document
            processor.process_document = AsyncMock(return_value=ProcessingResult(
                document_id=doc_id,
                success=True,
                chunk_count=3,
            ))
            
            result = await processor.reprocess_document(doc_id, ws_id)
        
        assert result.success is True
        processor.process_document.assert_called_once_with(doc_id, ws_id, progress_callback=None)
    
    @pytest.mark.asyncio
    async def test_delete_document_chunks(self, processor):
        """Test deleting document chunks."""
        doc_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_session.execute = AsyncMock(return_value=MagicMock(rowcount=5))
            
            deleted = await processor.delete_document_chunks(doc_id)
        
        assert deleted == 5


class TestProcessingProgress:
    """Tests for processing progress tracking."""
    
    def test_progress_creation(self):
        """Test creating progress object."""
        doc_id = uuid4()
        progress = ProcessingProgress(document_id=doc_id)
        
        assert progress.document_id == doc_id
        assert progress.stage == ProcessingStage.PARSING
        assert progress.progress == 0
        assert progress.message == ""
        assert progress.chunks_processed == 0
        assert progress.total_chunks == 0
        assert progress.error is None
    
    def test_progress_update(self):
        """Test updating progress."""
        doc_id = uuid4()
        progress = ProcessingProgress(document_id=doc_id)
        
        progress.stage = ProcessingStage.CHUNKING
        progress.progress = 30
        progress.message = "Chunking text..."
        progress.chunks_processed = 5
        progress.total_chunks = 10
        
        assert progress.stage == ProcessingStage.CHUNKING
        assert progress.progress == 30
        assert progress.message == "Chunking text..."
        assert progress.chunks_processed == 5
        assert progress.total_chunks == 10


class TestProcessingResult:
    """Tests for processing result."""
    
    def test_success_result(self):
        """Test successful result."""
        doc_id = uuid4()
        result = ProcessingResult(
            document_id=doc_id,
            success=True,
            chunk_count=10,
            total_tokens=5000,
            processing_time_ms=1500.0,
            stage=ProcessingStage.COMPLETED,
        )
        
        assert result.success is True
        assert result.chunk_count == 10
        assert result.total_tokens == 5000
        assert result.error is None
    
    def test_failure_result(self):
        """Test failure result."""
        doc_id = uuid4()
        result = ProcessingResult(
            document_id=doc_id,
            success=False,
            processing_time_ms=500.0,
            error="Embedding failed",
            stage=ProcessingStage.EMBEDDING,
        )
        
        assert result.success is False
        assert result.error == "Embedding failed"
        assert result.stage == ProcessingStage.EMBEDDING


class TestDocumentProcessorIntegration:
    """Integration tests for document processor."""
    
    @pytest.mark.asyncio
    async def test_full_pipeline_mock(self):
        """Test full pipeline with all mocks."""
        from engine.document_parser import get_document_parser
        from engine.chunker import get_text_chunker, ChunkConfig
        from engine.embeddings import get_embedding_service
        
        # Use real components but mock external calls
        parser = get_document_parser()
        chunker = get_text_chunker(ChunkConfig(chunk_size=100, chunk_overlap=20))
        
        mock_embedding = AsyncMock()
        mock_embedding.embed = AsyncMock(return_value=MagicMock(
            embeddings=[[0.1] * 768] * 5,
            model="nomic-embed-text",
            provider="ollama",
            token_count=250,
            latency_ms=200,
            dimensions=768,
        ))
        
        processor = DocumentProcessor(
            chunker=chunker,
            embedding_service=mock_embedding,
            enable_embeddings=True,
        )
        
        doc_id = uuid4()
        ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_session.add_all = MagicMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/test.txt",
                mime_type="text/plain",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            with patch("pathlib.Path.exists", return_value=True):
                # Mock parser.parse to avoid actual file reading
                processor.document_parser.parse = MagicMock(return_value=ParsedDocument(
                    content="Test content. " * 100,
                    metadata={"page_count": 1},
                    page_count=1,
                    word_count=200,
                ))
                
                result = await processor.process_document(doc_id, ws_id)
        
        assert result.success is True
        assert result.chunk_count > 0
        assert result.total_tokens > 0
        mock_embedding.embed.assert_called()


# Performance tests
class TestProcessorPerformance:
    """Performance tests for document processor."""

    @pytest.fixture
    def processor(self):
        """Create document processor with mocks for performance tests."""
        from unittest.mock import MagicMock, AsyncMock
        mock_parser = MagicMock()
        mock_parser.parse = MagicMock(return_value=ParsedDocument(
            content="Test document content. " * 50,
            metadata={"page_count": 1, "word_count": 100},
            page_count=1,
            word_count=100,
        ))
        mock_chunker = MagicMock()
        from engine.chunker import TextChunk
        mock_chunker.chunk = MagicMock(return_value=[
            TextChunk(content=f"Chunk {i}", chunk_index=i, token_count=50,
                      start_char=i * 50, end_char=(i + 1) * 50, metadata={})
            for i in range(3)
        ])
        mock_embedding_service = AsyncMock()
        mock_embedding_service.embed = AsyncMock(return_value=MagicMock(
            embeddings=[[0.1] * 768, [0.2] * 768, [0.3] * 768],
            model="nomic-embed-text",
            provider="ollama",
            token_count=150,
            latency_ms=100,
            dimensions=768,
        ))
        proc = DocumentProcessor(
            chunker=mock_chunker,
            embedding_service=mock_embedding_service,
            enable_embeddings=True,
        )
        proc.document_parser = mock_parser
        return proc
    
    @pytest.mark.asyncio
    async def test_processing_time_tracking(self, processor):
        """Test that processing time is tracked."""
        doc_id = uuid4()
        ws_id = uuid4()
        
        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_session.add_all = MagicMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            mock_doc = Document(
                id=doc_id,
                workspace_id=ws_id,
                storage_path="uploads/test.pdf",
                mime_type="application/pdf",
            )
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            
            with patch("pathlib.Path.exists", return_value=True):
                result = await processor.process_document(doc_id, ws_id)
        
        assert result.processing_time_ms > 0
        assert result.processing_time_ms < 10000  # Should be fast with mocks


class TestStoragePathContainment:
    """storage_path must never escape the storage root."""

    @pytest.mark.asyncio
    async def test_traversal_storage_path_rejected(self):
        # Minimal mocks: the pipeline must fail at the path check, before
        # any parser/chunker/embedding work happens.
        mock_parser = MagicMock()
        mock_chunker = MagicMock()
        proc = DocumentProcessor(
            chunker=mock_chunker,
            embedding_service=AsyncMock(),
            enable_embeddings=True,
        )
        proc.document_parser = mock_parser

        doc_id = uuid4()
        ws_id = uuid4()
        mock_doc = Document(
            id=doc_id, workspace_id=ws_id,
            storage_path="../../secrets.txt", mime_type="text/plain",
        )

        with patch("engine.document_processor.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock(
                return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_doc))
            )
            with patch("pathlib.Path.exists", return_value=True):
                result = await proc.process_document(doc_id, ws_id)

        assert result.success is False
        assert "invalid storage path" in (result.error or "").lower()
