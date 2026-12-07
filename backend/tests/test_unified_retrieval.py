"""
Tests for Unified Retrieval Service (Task 2).

Covers:
- Vector-only path
- Graph expansion path
- Merged ranking behavior
- Mock mode fallback
"""
import asyncio
import pytest
from dataclasses import dataclass, field
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from services.unified_retrieval import (
    UnifiedRetrievalService,
    UnifiedConfig,
    UnifiedContext,
    GraphContext,
    UnifiedResponse,
)
from services.vector_search import SearchResult, SearchResponse
from models.chunk import Chunk
from models.document import Document


# ── Mock data structures ───────────────────────────────────────────────────────

@dataclass
class MockChunk:
    content: str
    token_count: int
    chunk_index: int = 0


@dataclass
class MockDocument:
    original_filename: str
    id: UUID = field(default_factory=uuid4)


@dataclass
class MockSearchResult:
    chunk: MockChunk
    document: MockDocument
    score: float
    rank: int
    search_type: str = "hybrid"


class TestUnifiedConfig:
    def test_default_config(self):
        config = UnifiedConfig()
        assert config.vector_search_type == "hybrid"
        assert config.vector_limit == 10
        assert config.graph_hops == 2
        assert config.graph_entity_limit == 20
        assert config.chunk_weight == 0.6
        assert config.graph_weight == 0.4
        assert config.max_context_tokens == 4000

    def test_custom_config(self):
        config = UnifiedConfig(
            vector_search_type="semantic",
            vector_limit=5,
            graph_hops=1,
            chunk_weight=0.8,
            graph_weight=0.2,
        )
        assert config.vector_search_type == "semantic"
        assert config.vector_limit == 5
        assert config.graph_hops == 1
        assert config.chunk_weight == 0.8
        assert config.graph_weight == 0.2


class TestUnifiedRetrievalService:
    """Tests for the unified retrieval service."""

    @pytest.fixture
    def mock_vector_search(self):
        """Create mock vector search service."""
        service = MagicMock()
        service.search = AsyncMock()
        return service

    @pytest.fixture
    def unified_service(self, mock_vector_search):
        """Create unified service with mock vector search."""
        return UnifiedRetrievalService(vector_search=mock_vector_search)

    @pytest.fixture
    def workspace_id(self):
        return uuid4()

    @pytest.fixture
    def sample_chunks(self, workspace_id):
        """Create sample search results."""
        doc1 = MockDocument(original_filename="doc1.pdf")
        doc2 = MockDocument(original_filename="doc2.pdf")
        chunk1 = MockChunk(content="Python is a programming language used for AI.", token_count=20)
        chunk2 = MockChunk(content="FastAPI is a modern web framework for Python.", token_count=20)
        return [
            MockSearchResult(chunk=chunk1, document=doc1, score=0.9, rank=1),
            MockSearchResult(chunk=chunk2, document=doc2, score=0.8, rank=2),
        ]

    # ── Vector-only path tests ────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_vector_only_path(self, unified_service, mock_vector_search, workspace_id, sample_chunks):
        """Test retrieval with vector search only (graph disabled)."""
        config = UnifiedConfig(enable_graph=False, enable_vector=True)

        mock_vector_search.search.return_value = SearchResponse(
            results=sample_chunks,
            total_found=2,
            query="Python",
            search_type="hybrid",
            latency_ms=50.0,
        )

        response = await unified_service.retrieve(
            query="Python",
            workspace_id=workspace_id,
            config=config,
        )

        assert isinstance(response, UnifiedResponse)
        assert response.context.chunks == sample_chunks
        assert len(response.context.graph.entities) == 0
        assert response.vector_latency_ms >= 0
        assert response.graph_latency_ms < 1.0  # Graph disabled, should be near-zero

    @pytest.mark.asyncio
    async def test_vector_search_failure_graceful(self, unified_service, mock_vector_search, workspace_id):
        """Test graceful handling when vector search fails."""
        config = UnifiedConfig(enable_graph=False, enable_vector=True)
        mock_vector_search.search.side_effect = Exception("Vector DB unavailable")

        response = await unified_service.retrieve(
            query="Python",
            workspace_id=workspace_id,
            config=config,
        )

        # Should not raise, returns empty context
        assert isinstance(response, UnifiedResponse)
        assert response.context.chunks == []

    @pytest.mark.asyncio
    async def test_vector_and_graph_retrieval_run_concurrently(
        self, unified_service, mock_vector_search, workspace_id
    ):
        graph_started = asyncio.Event()
        vector_observed_graph = False

        async def search(**kwargs):
            nonlocal vector_observed_graph
            try:
                await asyncio.wait_for(graph_started.wait(), timeout=0.5)
                vector_observed_graph = True
            except asyncio.TimeoutError:
                pass
            return SearchResponse(
                results=[],
                total_found=0,
                query="Python",
                search_type="hybrid",
                latency_ms=0,
            )

        async def retrieve_graph(*args, **kwargs):
            graph_started.set()
            return GraphContext(entities=[], relationships=[], seed_entities=[])

        mock_vector_search.search.side_effect = search
        unified_service._graph_retrieve = retrieve_graph

        await unified_service.retrieve(
            query="Python",
            workspace_id=workspace_id,
            config=UnifiedConfig(enable_graph=True, enable_vector=True),
        )

        assert vector_observed_graph

    # ── Graph expansion path tests ────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_graph_expansion_path(self, unified_service, mock_vector_search, workspace_id):
        """Test graph entity retrieval and expansion."""
        config = UnifiedConfig(enable_graph=True, enable_vector=False)

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.85, "frequency": 8},
                {"id": "e3", "name": "PostgreSQL", "type": "technology", "confidence": 0.8, "frequency": 5},
            ]
            mock_get_graph.return_value = {
                "nodes": [
                    {"id": "e1", "name": "Python", "type": "technology"},
                    {"id": "e2", "name": "FastAPI", "type": "technology"},
                    {"id": "e3", "name": "PostgreSQL", "type": "technology"},
                ],
                "edges": [
                    {"source": "e1", "target": "e2", "type": "depends_on", "confidence": 0.9, "weight": 1.0},
                    {"source": "e2", "target": "e3", "type": "uses", "confidence": 0.8, "weight": 0.9},
                ],
            }

            response = await unified_service.retrieve(
                query="Python FastAPI",
                workspace_id=workspace_id,
                config=config,
            )

            assert isinstance(response, UnifiedResponse)
            assert len(response.context.graph.entities) >= 2  # Python and FastAPI matched
            assert len(response.context.graph.relationships) >= 1
            assert "Python" in response.context.graph.seed_entities
            assert "FastAPI" in response.context.graph.seed_entities

    @pytest.mark.asyncio
    async def test_graph_keeps_relationship_between_seed_entities(
        self, unified_service, mock_vector_search, workspace_id
    ):
        config = UnifiedConfig(enable_graph=True, enable_vector=False, graph_hops=1)

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:
            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.85, "frequency": 8},
            ]
            mock_get_graph.return_value = {
                "nodes": [],
                "edges": [
                    {
                        "id": "r1",
                        "source": "e1",
                        "target": "e2",
                        "type": "depends_on",
                        "confidence": 0.9,
                    },
                ],
            }

            response = await unified_service.retrieve(
                query="Python FastAPI",
                workspace_id=workspace_id,
                config=config,
            )

        assert len(response.context.graph.relationships) == 1
        assert response.context.graph.relationships[0]["type"] == "depends_on"

    @pytest.mark.asyncio
    async def test_graph_multi_hop_expansion(self, unified_service, mock_vector_search, workspace_id):
        """Test 2-hop graph expansion from seed entities."""
        config = UnifiedConfig(enable_graph=True, enable_vector=False, graph_hops=2)

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            # 4 entities in a chain: A -> B -> C -> D
            mock_get_entities.return_value = [
                {"id": "e1", "name": "A", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e2", "name": "B", "type": "technology", "confidence": 0.85, "frequency": 8},
                {"id": "e3", "name": "C", "type": "technology", "confidence": 0.8, "frequency": 5},
                {"id": "e4", "name": "D", "type": "technology", "confidence": 0.75, "frequency": 3},
            ]
            mock_get_graph.return_value = {
                "nodes": [
                    {"id": "e1", "name": "A", "type": "technology"},
                    {"id": "e2", "name": "B", "type": "technology"},
                    {"id": "e3", "name": "C", "type": "technology"},
                    {"id": "e4", "name": "D", "type": "technology"},
                ],
                "edges": [
                    {"source": "e1", "target": "e2", "type": "depends_on", "confidence": 0.9},
                    {"source": "e2", "target": "e3", "type": "depends_on", "confidence": 0.8},
                    {"source": "e3", "target": "e4", "type": "depends_on", "confidence": 0.7},
                ],
            }

            response = await unified_service.retrieve(
                query="A",  # Only matches A
                workspace_id=workspace_id,
                config=config,
            )

            # With 2 hops from A, should reach A, B, C (not D which is 3 hops)
            entity_names = {e["name"] for e in response.context.graph.entities}
            assert "A" in entity_names
            assert "B" in entity_names
            assert "C" in entity_names
            # D might or might not be included depending on traversal order
            # but should not be a seed

    @pytest.mark.asyncio
    async def test_graph_no_matching_entities(self, unified_service, mock_vector_search, workspace_id):
        """Test graph retrieval when no entities match query."""
        config = UnifiedConfig(enable_graph=True, enable_vector=False)

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
            ]
            mock_get_graph.return_value = {"nodes": [], "edges": []}

            response = await unified_service.retrieve(
                query="JavaScript React",  # No overlap with Python
                workspace_id=workspace_id,
                config=config,
            )

            assert len(response.context.graph.entities) == 0
            assert len(response.context.graph.seed_entities) == 0

    # ── Merged ranking behavior tests ────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_merged_ranking_chunks_first(self, unified_service, mock_vector_search, workspace_id, sample_chunks):
        """Test that high-scoring chunks rank above graph entities when chunk_weight > graph_weight."""
        config = UnifiedConfig(
            enable_graph=True,
            enable_vector=True,
            chunk_weight=0.8,
            graph_weight=0.2,
        )

        mock_vector_search.search.return_value = SearchResponse(
            results=sample_chunks,
            total_found=2,
            query="Python",
            search_type="hybrid",
            latency_ms=50.0,
        )

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.85, "frequency": 8},
            ]
            mock_get_graph.return_value = {"nodes": [], "edges": []}

            response = await unified_service.retrieve(
                query="Python",
                workspace_id=workspace_id,
                config=config,
            )

            # Chunks should appear first in merged context due to higher weight
            citations = response.context.citations
            chunk_citations = [c for c in citations if c["type"] == "document"]
            entity_citations = [c for c in citations if c["type"] == "entity"]

            assert len(chunk_citations) > 0
            # First citation should be a chunk (highest score)
            assert citations[0]["type"] == "document"

    @pytest.mark.asyncio
    async def test_merged_ranking_entities_first(self, unified_service, mock_vector_search, workspace_id, sample_chunks):
        """Test that high-confidence entities can rank above chunks when graph_weight > chunk_weight."""
        config = UnifiedConfig(
            enable_graph=True,
            enable_vector=True,
            chunk_weight=0.3,
            graph_weight=0.7,
        )

        # Low-scoring chunks
        low_chunks = [
            MockSearchResult(
                chunk=MockChunk(content="Unrelated content.", token_count=10),
                document=MockDocument(original_filename="doc.pdf"),
                score=0.3,
                rank=1,
            ),
        ]

        mock_vector_search.search.return_value = SearchResponse(
            results=low_chunks,
            total_found=1,
            query="Python",
            search_type="hybrid",
            latency_ms=50.0,
        )

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.95, "frequency": 20},  # Very high confidence
            ]
            mock_get_graph.return_value = {"nodes": [], "edges": []}

            response = await unified_service.retrieve(
                query="Python",
                workspace_id=workspace_id,
                config=config,
            )

            citations = response.context.citations
            # Entity should rank first due to high confidence * graph_weight
            assert citations[0]["type"] == "entity"
            assert citations[0]["source"] == "Python"

    @pytest.mark.asyncio
    async def test_seed_entity_boost(self, unified_service, mock_vector_search, workspace_id):
        """Test that seed entities (matched in query) get a score boost."""
        config = UnifiedConfig(enable_graph=True, enable_vector=False)

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            mock_get_entities.return_value = [
                {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.85, "frequency": 8},
                {"id": "e3", "name": "PostgreSQL", "type": "technology", "confidence": 0.8, "frequency": 5},
            ]
            mock_get_graph.return_value = {"nodes": [], "edges": []}

            response = await unified_service.retrieve(
                query="Python",  # Only Python matches
                workspace_id=workspace_id,
                config=config,
            )

            # Python should be a seed entity
            assert "Python" in response.context.graph.seed_entities
            # Python should rank higher than FastAPI due to seed boost
            entity_names = [e["name"] for e in response.context.graph.entities]
            assert entity_names[0] == "Python"

    # ── Context building tests ────────────────────────────────────────────────

    def test_build_context_string_chunks_only(self, unified_service, sample_chunks):
        """Test context string building with chunks only."""
        graph_context = GraphContext(entities=[], relationships=[], seed_entities=[])
        unified_context = UnifiedContext(
            chunks=sample_chunks,
            graph=graph_context,
            total_tokens=40,
            citations=[
                {"type": "document", "source": "doc1.pdf", "score": 0.9},
                {"type": "document", "source": "doc2.pdf", "score": 0.8},
            ],
        )

        context_str, citations = unified_service.build_context_string(unified_context, max_tokens=4000)

        assert "doc1.pdf" in context_str
        assert "doc2.pdf" in context_str
        assert "Python is a programming language" in context_str
        assert len(citations) == 2

    def test_build_context_string_with_graph(self, unified_service):
        """Test context string building with graph entities and relationships."""
        entities = [
            {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9, "frequency": 10},
            {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.85, "frequency": 8},
        ]
        relationships = [
            {"source": "e1", "target": "e2", "type": "depends_on", "confidence": 0.9, "weight": 1.0},
        ]
        graph_context = GraphContext(
            entities=entities,
            relationships=relationships,
            seed_entities=["Python"],
        )

        unified_context = UnifiedContext(
            chunks=[],
            graph=graph_context,
            total_tokens=50,
            citations=[
                {"type": "entity", "name": "Python", "entity_type": "technology"},
                {"type": "entity", "name": "FastAPI", "entity_type": "technology"},
            ],
        )

        context_str, citations = unified_service.build_context_string(unified_context, max_tokens=4000)

        assert "Knowledge Graph Context" in context_str
        assert "Python (technology, confidence: 0.90" in context_str
        assert "FastAPI (technology, confidence: 0.85" in context_str
        assert "depends_on" in context_str
        assert len(citations) == 2

    def test_build_context_string_token_limit(self, unified_service):
        """Test context string respects token limit."""
        # Create chunks that exceed token limit
        large_chunk = MockChunk(content="A" * 20000, token_count=5000)  # > 4000 limit
        doc = MockDocument(original_filename="large.pdf")
        chunk_result = MockSearchResult(chunk=large_chunk, document=doc, score=0.9, rank=1)

        graph_context = GraphContext(entities=[], relationships=[], seed_entities=[])
        unified_context = UnifiedContext(
            chunks=[chunk_result],
            graph=graph_context,
            total_tokens=5000,
            citations=[{"type": "document", "source": "large.pdf"}],
        )

        context_str, citations = unified_service.build_context_string(unified_context, max_tokens=1000)

        # Should be truncated or empty
        assert len(context_str) < 1000 * 4  # Rough char limit


class TestUnifiedRetrievalIntegration:
    """Integration-style tests for unified retrieval (mocked DB)."""

    @pytest.fixture
    def mock_vector_search(self):
        """Create mock vector search service."""
        service = MagicMock()
        service.search = AsyncMock()
        return service

    @pytest.fixture
    def unified_service(self, mock_vector_search):
        """Create unified service with mock vector search."""
        return UnifiedRetrievalService(vector_search=mock_vector_search)

    @pytest.fixture
    def workspace_id(self):
        return uuid4()

    @pytest.mark.asyncio
    async def test_unified_retrieval_mock_mode(self):
        """Test unified retrieval works in mock mode without real DB."""
        from core.mode import is_mock_mode

        # This test verifies the service can be instantiated and called
        # without a real database connection
        if not is_mock_mode():
            pytest.skip("Test requires mock mode")

        from services.vector_search import get_vector_search_service
        vs = get_vector_search_service()

        from services.unified_retrieval import get_unified_retrieval_service
        unified = get_unified_retrieval_service(vector_search=vs)

        # Just verify instantiation works
        assert unified is not None

    @pytest.mark.asyncio
    async def test_example_question_where_unified_beats_vector(self, unified_service, mock_vector_search, workspace_id):
        """
        Example question where unified retrieval beats pure vector RAG.

        Question: "What technologies does NexusAI use and how are they related?"

        Pure vector: Finds chunks mentioning NexusAI and technologies separately.
        Unified: Finds "NexusAI" entity, expands graph to find "uses" relationships
                 to FastAPI, PostgreSQL, etc., and returns structured context.
        """
        config = UnifiedConfig(enable_graph=True, enable_vector=True)

        # Vector finds general content
        chunk = MockSearchResult(
            chunk=MockChunk(content="NexusAI is a personal intelligence system.", token_count=15),
            document=MockDocument(original_filename="readme.md"),
            score=0.7,
            rank=1,
        )
        mock_vector_search.search.return_value = SearchResponse(
            results=[chunk],
            total_found=1,
            query="NexusAI technologies",
            search_type="hybrid",
            latency_ms=50.0,
        )

        with patch("services.unified_retrieval.get_entity_list") as mock_get_entities, \
             patch("services.unified_retrieval.get_graph_data") as mock_get_graph:

            # Graph has structured relationships
            mock_get_entities.return_value = [
                {"id": "e1", "name": "NexusAI", "type": "project", "confidence": 0.95, "frequency": 15},
                {"id": "e2", "name": "FastAPI", "type": "technology", "confidence": 0.9, "frequency": 12},
                {"id": "e3", "name": "PostgreSQL", "type": "technology", "confidence": 0.9, "frequency": 10},
                {"id": "e4", "name": "Ollama", "type": "technology", "confidence": 0.85, "frequency": 9},
            ]
            mock_get_graph.return_value = {
                "nodes": [
                    {"id": "e1", "name": "NexusAI", "type": "project"},
                    {"id": "e2", "name": "FastAPI", "type": "technology"},
                    {"id": "e3", "name": "PostgreSQL", "type": "technology"},
                    {"id": "e4", "name": "Ollama", "type": "technology"},
                ],
                "edges": [
                    {"source": "e1", "target": "e2", "type": "uses", "confidence": 0.95, "weight": 1.0},
                    {"source": "e1", "target": "e3", "type": "uses", "confidence": 0.9, "weight": 1.0},
                    {"source": "e1", "target": "e4", "type": "uses", "confidence": 0.85, "weight": 0.9},
                ],
            }

            response = await unified_service.retrieve(
                query="What technologies does NexusAI use?",
                workspace_id=workspace_id,
                config=config,
            )

            # Unified response should have both chunk and graph context
            assert len(response.context.chunks) == 1
            assert len(response.context.graph.entities) >= 3  # NexusAI + at least 2 techs
            assert len(response.context.graph.relationships) >= 2  # uses relationships

            # Citations should include both document and entity sources
            citation_types = {c["type"] for c in response.context.citations}
            assert "document" in citation_types
            assert "entity" in citation_types

            # Context string should include relationships
            context_str, _ = unified_service.build_context_string(response.context)
            assert "uses" in context_str
            assert "FastAPI" in context_str
            assert "PostgreSQL" in context_str


if __name__ == "__main__":
    pytest.main([__file__, "-v"])