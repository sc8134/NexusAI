"""
Tests for vector search service.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from engine.vector_search import (
    get_vector_search_service,
    VectorSearchService,
    SearchConfig,
    SearchResult,
    SearchResponse,
)
from models.chunk import Chunk
from models.document import Document


@pytest.mark.integration
@pytest.mark.skip(reason="integration test: requires live PostgreSQL")
class TestSearchConfig:
    """Tests for search configuration."""
    
    def test_default_config(self):
        """Test default search configuration."""
        config = SearchConfig()
        
        assert config.default_limit == 10
        assert config.max_limit == 100
        assert config.similarity_threshold == 0.0
        assert config.semantic_weight == 0.7
        assert config.keyword_weight == 0.3
        assert config.enable_rerank is True
        assert config.rerank_top_k == 50
        assert config.enable_semantic is False
    
    def test_custom_config(self):
        """Test custom configuration."""
        config = SearchConfig(
            default_limit=20,
            similarity_threshold=0.5,
            semantic_weight=0.8,
            keyword_weight=0.2,
        )
        
        assert config.default_limit == 20
        assert config.similarity_threshold == 0.5
        assert config.semantic_weight == 0.8


@pytest.mark.integration
@pytest.mark.skip(reason="integration test: requires live PostgreSQL")
class TestVectorSearchService:
    """Tests for vector search service."""
    
    @pytest.fixture
    def mock_embedding_service(self):
        """Create mock embedding service."""
        service = AsyncMock()
        service.dimensions = 768
        service.model_name = "nomic-embed-text"
        service.provider_name = "ollama"
        service.embed_query = AsyncMock(return_value=[0.1] * 768)
        service.embed = AsyncMock(return_value=MagicMock(
            embeddings=[[0.1] * 768],
            model="nomic-embed-text",
            provider="ollama",
            token_count=10,
            latency_ms=50.0,
            dimensions=768,
        ))
        return service
    
    @pytest.fixture
    def search_service(self, mock_embedding_service):
        """Create search service with mock embedding."""
        return VectorSearchService(
            config=SearchConfig(enable_semantic=True),
            embedding_service=mock_embedding_service,
        )
    
    def test_initialization(self, search_service, mock_embedding_service):
        """Test service initialization."""
        assert search_service.embedding_service == mock_embedding_service
        assert search_service.config.default_limit == 10
        assert search_service.dimensions == 768
        assert search_service.model_name == "nomic-embed-text"
        assert search_service.provider_name == "ollama"
    
    @pytest.mark.asyncio
    async def test_semantic_search_empty_results(self, search_service):
        """Test semantic search with no results."""
        # Mock database session
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        
        with patch("engine.vector_search.get_db_context") as mock_db:
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            response = await search_service.semantic_search(
                query="test query",
                workspace_id=uuid4(),
                limit=10,
            )
        
        assert isinstance(response, SearchResponse)
        assert response.results == []
        assert response.total_found == 0
        assert response.search_type == "semantic"
        assert response.latency_ms >= 0
    
    @pytest.mark.asyncio
    async def test_keyword_search_empty_results(self, search_service):
        """Test keyword search with no results."""
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        
        with patch("engine.vector_search.get_db_context") as mock_db:
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            response = await search_service.keyword_search(
                query="test query",
                workspace_id=uuid4(),
                limit=10,
            )
        
        assert response.results == []
        assert response.search_type == "keyword"
    
    @pytest.mark.asyncio
    async def test_hybrid_search_rrf(self, search_service):
        """Test hybrid search with reciprocal rank fusion."""
        # Create mock results
        doc1 = Document(id=uuid4(), original_filename="doc1.pdf")
        doc2 = Document(id=uuid4(), original_filename="doc2.pdf")
        chunk1 = Chunk(id=uuid4(), document_id=doc1.id, content="Content 1")
        chunk2 = Chunk(id=uuid4(), document_id=doc2.id, content="Content 2")
        
        sem_results = [
            SearchResult(chunk=chunk1, document=doc1, score=0.9, search_type="semantic", rank=1),
            SearchResult(chunk=chunk2, document=doc2, score=0.8, search_type="semantic", rank=2),
        ]
        
        kw_results = [
            SearchResult(chunk=chunk2, document=doc2, score=0.95, search_type="keyword", rank=1),
            SearchResult(chunk=chunk1, document=doc1, score=0.85, search_type="keyword", rank=2),
        ]
        
        # Mock both searches
        search_service.semantic_search = AsyncMock(return_value=SearchResponse(
            results=sem_results,
            total_found=2,
            query="test",
            search_type="semantic",
            latency_ms=10,
            embedding_latency_ms=5,
        ))
        
        search_service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=kw_results,
            total_found=2,
            query="test",
            search_type="keyword",
            latency_ms=5,
        ))
        
        response = await search_service.hybrid_search(
            query="test query",
            workspace_id=uuid4(),
            limit=10,
        )
        
        assert response.search_type == "hybrid"
        assert len(response.results) == 2
        # Both results should appear in fused results
        chunk_ids = {r.chunk.id for r in response.results}
        assert chunk1.id in chunk_ids
        assert chunk2.id in chunk_ids
    
    def test_rrf_scoring(self, search_service):
        """Test Reciprocal Rank Fusion scoring."""
        doc1 = Document(id=uuid4(), original_filename="doc1.pdf")
        doc2 = Document(id=uuid4(), original_filename="doc2.pdf")
        chunk1 = Chunk(id=uuid4(), document_id=doc1.id, content="Content 1")
        chunk2 = Chunk(id=uuid4(), document_id=doc2.id, content="Content 2")
        
        sem_results = [
            SearchResult(chunk=chunk1, document=doc1, score=0.9, search_type="semantic", rank=1),
            SearchResult(chunk=chunk2, document=doc2, score=0.8, search_type="semantic", rank=2),
        ]
        
        kw_results = [
            SearchResult(chunk=chunk2, document=doc2, score=0.95, search_type="keyword", rank=1),
        ]
        
        fused = search_service._reciprocal_rank_fusion(sem_results, kw_results, k=60)
        
        assert len(fused) == 2
        # chunk2 appears in both lists at rank 1 and 2
        # chunk1 appears only in semantic at rank 1
        # RRF scores:
        # chunk1: 1/(60+1) = 0.0164
        # chunk2: 1/(60+2) + 1/(60+1) = 0.0161 + 0.0164 = 0.0325
        # So chunk2 should rank higher
        
        assert fused[0].chunk.id == chunk2.id
        assert fused[1].chunk.id == chunk1.id
        assert fused[0].score > fused[1].score


@pytest.mark.integration
@pytest.mark.skip(reason="integration test: requires live PostgreSQL")
class TestSearchResult:
    """Tests for search result models."""
    
    def test_search_result_creation(self):
        """Test creating search result."""
        doc = Document(id=uuid4(), original_filename="test.pdf")
        chunk = Chunk(id=uuid4(), document_id=doc.id, content="Test content")
        
        result = SearchResult(
            chunk=chunk,
            document=doc,
            score=0.95,
            search_type="semantic",
            rank=1,
        )
        
        assert result.chunk == chunk
        assert result.document == doc
        assert result.score == 0.95
        assert result.search_type == "semantic"
        assert result.rank == 1
    
    def test_search_response_creation(self):
        """Test creating search response."""
        doc = Document(id=uuid4(), original_filename="test.pdf")
        chunk = Chunk(id=uuid4(), document_id=doc.id, content="Test content")
        result = SearchResult(
            chunk=chunk,
            document=doc,
            score=0.95,
            search_type="semantic",
            rank=1,
        )
        
        response = SearchResponse(
            results=[result],
            total_found=1,
            query="test",
            search_type="semantic",
            latency_ms=50.0,
            embedding_latency_ms=10.0,
        )
        
        assert len(response.results) == 1
        assert response.total_found == 1
        assert response.query == "test"
        assert response.latency_ms == 50.0


@pytest.mark.integration
@pytest.mark.skip(reason="integration test: requires live PostgreSQL")
class TestSearchIntegration:
    """Integration-style tests for search service."""
    
    @pytest.mark.asyncio
    async def test_search_type_routing(self):
        """Test that search method routes to correct handler."""
        service = VectorSearchService(config=SearchConfig(enable_semantic=True))
        
        # Mock the individual search methods
        service.semantic_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="test", search_type="semantic", latency_ms=10
        ))
        service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="test", search_type="keyword", latency_ms=10
        ))
        service.hybrid_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="test", search_type="hybrid", latency_ms=10
        ))
        
        # Test semantic
        await service.search("test", uuid4(), search_type="semantic")
        service.semantic_search.assert_called_once()
        
        # Test keyword
        await service.search("test", uuid4(), search_type="keyword")
        service.keyword_search.assert_called_once()
        
        # Test hybrid
        await service.search("test", uuid4(), search_type="hybrid")
        service.hybrid_search.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_invalid_search_type(self):
        """Test error on invalid search type."""
        service = get_vector_search_service()
        
        with pytest.raises(ValueError, match="Unknown search type"):
            await service.search("test", uuid4(), search_type="invalid")


# Mock-based tests for database operations
@pytest.mark.integration
@pytest.mark.skip(reason="integration test: requires live PostgreSQL")
class TestVectorSearchDatabase:
    """Tests for database operations (mocked)."""
    
    @pytest.mark.asyncio
    async def test_semantic_search_query_building(self):
        """Test that semantic search builds correct query."""
        from engine.vector_search import VectorSearchService
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession
        
        service = VectorSearchService()
        
        # Create mock session
        mock_session = AsyncMock(spec=AsyncSession)
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)
        
        with patch("engine.vector_search.get_db_context") as mock_db:
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            await service._semantic_search_db(
                session=mock_session,
                query_embedding=[0.1] * 768,
                workspace_id=uuid4(),
                limit=10,
                document_ids=None,
                similarity_threshold=0.0,
            )
        
        # Verify query was executed
        mock_session.execute.assert_called_once()
        # The query should be a select statement
        call_args = mock_session.execute.call_args[0][0]
        assert isinstance(call_args, select)
    
    @pytest.mark.asyncio
    async def test_get_index_stats(self):
        """Test getting index statistics."""
        service = VectorSearchService()
        
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        # First call: total with embeddings
        # Second call: total chunks
        # Third call: index info
        mock_session.execute.side_effect = [
            MagicMock(scalar=MagicMock(return_value=100)),  # with embeddings
            MagicMock(scalar=MagicMock(return_value=150)),  # total
            MagicMock(all=MagicMock(return_value=[  # indexes
                ("ix_chunks_embedding_hnsw", "10 MB"),
            ])),
        ]
        
        with patch("engine.vector_search.get_db_context") as mock_db:
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock(return_value=None)
            
            stats = await service.get_index_stats()
        
        assert stats["total_chunks"] == 150
        assert stats["chunks_with_embeddings"] == 100
        assert stats["embedding_coverage"] == 100/150
        assert len(stats["indexes"]) == 1
        assert stats["embedding_dimensions"] == 768


class TestNativeHybridSearch:
    """Ollama-free search coverage for the native retrieval path."""

    def test_native_bm25_prefers_chunks_matching_multiple_query_terms(self):
        from engine.vector_search import _bm25_scores

        scores = _bm25_scores(
            "postgresql index",
            [
                "PostgreSQL uses a vector index for similarity search.",
                "PostgreSQL stores the workspace metadata.",
                "The index contains unrelated records and a long description " * 3,
            ],
        )

        assert scores[0] > scores[1]
        assert scores[0] > scores[2]

    @pytest.mark.asyncio
    async def test_default_hybrid_search_skips_semantic_provider(self):
        service = VectorSearchService(
            config=SearchConfig(enable_semantic=False),
            embedding_service=MagicMock(),
        )
        doc = Document(id=uuid4(), original_filename="local.txt")
        chunk = Chunk(id=uuid4(), document_id=doc.id, content="Nexus uses a knowledge graph.")
        keyword_result = SearchResult(
            chunk=chunk,
            document=doc,
            score=0.8,
            search_type="keyword",
            rank=1,
        )
        service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=[keyword_result],
            total_found=1,
            query="knowledge graph",
            search_type="keyword",
            latency_ms=2,
        ))
        service.semantic_search = AsyncMock(side_effect=AssertionError("must not call Ollama"))

        response = await service.hybrid_search(
            query="knowledge graph",
            workspace_id=uuid4(),
            limit=5,
        )

        assert response.search_type == "keyword"
        assert response.results == [keyword_result]
        assert response.results[0].search_type == "keyword"
        service.semantic_search.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_semantic_failure_keeps_keyword_results(self):
        service = VectorSearchService(
            config=SearchConfig(enable_semantic=True),
            embedding_service=MagicMock(),
        )
        doc = Document(id=uuid4(), original_filename="local.txt")
        chunk = Chunk(id=uuid4(), document_id=doc.id, content="Nexus uses a knowledge graph.")
        keyword_result = SearchResult(
            chunk=chunk,
            document=doc,
            score=0.8,
            search_type="keyword",
            rank=1,
        )
        service.semantic_search = AsyncMock(side_effect=RuntimeError("Ollama offline"))
        service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=[keyword_result],
            total_found=1,
            query="knowledge graph",
            search_type="keyword",
            latency_ms=2,
        ))

        response = await service.hybrid_search(
            query="knowledge graph",
            workspace_id=uuid4(),
            limit=5,
        )

        assert len(response.results) == 1
        assert response.results[0].chunk.id == chunk.id
        assert response.search_type == "keyword"
        assert response.results[0].search_type == "keyword"

    @pytest.mark.asyncio
    async def test_semantic_request_falls_back_to_native_keyword_search(self):
        service = VectorSearchService(
            config=SearchConfig(enable_semantic=False),
            embedding_service=MagicMock(),
        )
        service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=[],
            total_found=0,
            query="nexus",
            search_type="keyword",
            latency_ms=1,
        ))
        service.semantic_search = AsyncMock(side_effect=AssertionError("must not call Ollama"))

        response = await service.search(
            query="nexus",
            workspace_id=uuid4(),
            search_type="semantic",
        )

        assert response.search_type == "keyword"
        service.keyword_search.assert_awaited_once()
        service.semantic_search.assert_not_awaited()


class TestSimilarityThresholdForwarding:
    """search() must forward similarity_threshold to the underlying engines."""

    @pytest.mark.asyncio
    async def test_semantic_branch_forwards_threshold(self):
        from uuid import uuid4
        from engine.vector_search import VectorSearchService, SearchConfig, SearchResponse

        service = VectorSearchService(config=SearchConfig(enable_semantic=True))
        service.semantic_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="q", search_type="semantic", latency_ms=0.0,
        ))

        await service.search("q", uuid4(), search_type="semantic", limit=5,
                             similarity_threshold=0.8)

        service.semantic_search.assert_awaited_once()
        kwargs = service.semantic_search.await_args.kwargs
        assert kwargs.get("similarity_threshold") == 0.8

    @pytest.mark.asyncio
    async def test_hybrid_branch_forwards_threshold(self):
        from uuid import uuid4
        from engine.vector_search import VectorSearchService, SearchConfig, SearchResponse

        service = VectorSearchService(config=SearchConfig(enable_semantic=True))
        service.hybrid_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="q", search_type="hybrid", latency_ms=0.0,
        ))

        await service.search("q", uuid4(), search_type="hybrid", limit=5,
                             similarity_threshold=0.75)

        service.hybrid_search.assert_awaited_once()
        kwargs = service.hybrid_search.await_args.kwargs
        assert kwargs.get("similarity_threshold") == 0.75

    @pytest.mark.asyncio
    async def test_hybrid_passes_threshold_to_semantic_leg(self):
        from uuid import uuid4
        from engine.vector_search import VectorSearchService, SearchConfig, SearchResponse

        service = VectorSearchService(config=SearchConfig(enable_semantic=True))
        service.semantic_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="q", search_type="semantic", latency_ms=0.0,
        ))
        service.keyword_search = AsyncMock(return_value=SearchResponse(
            results=[], total_found=0, query="q", search_type="keyword", latency_ms=0.0,
        ))

        response = await service.hybrid_search(
            "q", uuid4(), limit=5, similarity_threshold=0.9,
        )
        assert response is not None
        kwargs = service.semantic_search.await_args.kwargs
        assert kwargs.get("similarity_threshold") == 0.9
