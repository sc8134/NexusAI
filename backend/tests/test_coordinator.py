"""
Tests for QueryCoordinator (Phase D).

Mocks all IO (vector search, graph functions, LLM) so tests are
deterministic and require no live services.
"""
import asyncio
import pytest
from dataclasses import dataclass, field
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from engine.coordinator import QueryCoordinator, _citations_resolve
from engine.cross_doc_synthesis import EvidencePiece, QuestionType
from engine.vector_search import SearchResponse, SearchResult


# ---------------------------------------------------------------------------
# Shared mocks
# ---------------------------------------------------------------------------

def _make_search_response(chunks: list = None) -> SearchResponse:
    return SearchResponse(
        results=chunks or [],
        total_found=len(chunks or []),
        query="q",
        search_type="keyword",
        latency_ms=1.0,
    )


def _make_unified_response():
    from engine.unified_retrieval import UnifiedResponse, UnifiedContext, GraphContext
    return UnifiedResponse(
        context=UnifiedContext(
            chunks=[],
            graph=GraphContext(entities=[], relationships=[], seed_entities=[]),
            total_tokens=0,
            citations=[],
        ),
        query="q",
        vector_latency_ms=1.0,
        graph_latency_ms=1.0,
        merge_latency_ms=0.5,
        total_latency_ms=2.5,
    )


@pytest.fixture
def mock_vector_search():
    svc = MagicMock()
    svc.search = AsyncMock(return_value=_make_search_response())
    return svc


@pytest.fixture
def mock_unified(mock_vector_search):
    svc = MagicMock()
    svc.retrieve = AsyncMock(return_value=_make_unified_response())
    return svc


@pytest.fixture
def mock_llm():
    svc = MagicMock()
    svc.health_check = AsyncMock(return_value={"healthy": True})
    svc.stream_chat = AsyncMock(return_value=iter([]))
    return svc


@pytest.fixture
def coordinator(mock_vector_search, mock_unified, mock_llm):
    return QueryCoordinator(
        vector_search=mock_vector_search,
        unified_retrieval=mock_unified,
        llm_service=mock_llm,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestNativeFastRoute:
    """Fast questions must never reach the LLM or the graph."""

    @pytest.mark.asyncio
    async def test_single_source_high_confidence_uses_fast_path(
        self, coordinator, mock_llm, mock_unified
    ):
        result = await coordinator.handle(
            "in this document what is the conclusion?",
            uuid4(),
        )
        assert result.method == "native_fast"
        assert result.used_ollama is False
        # Unified retrieval (graph) must not have been called
        mock_unified.retrieve.assert_not_awaited()
        # LLM health must not have been probed
        mock_llm.health_check.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_fast_path_uses_keyword_search(self, coordinator, mock_vector_search):
        await coordinator.handle("in this document summarize section 2", uuid4())
        mock_vector_search.search.assert_awaited_once()
        _, kwargs = mock_vector_search.search.await_args
        assert kwargs.get("search_type") == "keyword"


class TestNativeFullWithBoost:
    """Heavy questions get unified retrieval + native floor + optional boost."""

    @pytest.mark.asyncio
    async def test_comparison_uses_full_path(self, coordinator, mock_unified):
        result = await coordinator.handle(
            "compare the architecture across all documents", uuid4(),
        )
        assert result.method in ("native_full", "boosted")
        mock_unified.retrieve.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_boost_accepted_when_citations_resolve(
        self, coordinator, mock_llm, mock_unified
    ):
        """LLM boost ships when every citation exists in native evidence."""
        # Build a fake evidence piece so the gate can resolve citations
        ep = EvidencePiece(
            document_id=uuid4(),
            document_name="report.pdf",
            chunk_index=0,
            content="Evidence text",
            score=0.9,
            source_type="chunk",
        )
        with patch("engine.coordinator.collect_evidence", return_value=[ep]), \
             patch("engine.coordinator.synthesize_structured",
                   return_value=("native answer", [])), \
             patch("engine.coordinator.synthesize_with_llm",
                   new=AsyncMock(return_value=("boosted answer",
                       [{"type": "document", "document": "report.pdf",
                         "chunk_index": 0, "score": 0.9}], 50))), \
             patch("engine.coordinator._ollama_healthy", new=AsyncMock(return_value=True)):
            result = await coordinator.handle(
                "compare the system architecture across all documents",
                uuid4(),
            )

        assert result.method == "boosted"
        assert result.answer == "boosted answer"
        assert result.used_ollama is True
        assert result.tokens_used == 50

    @pytest.mark.asyncio
    async def test_unresolvable_citation_falls_back_to_native(
        self, coordinator, mock_llm
    ):
        """Citation naming a document not in evidence → native answer ships."""
        ep = EvidencePiece(
            document_id=uuid4(),
            document_name="real_doc.pdf",
            chunk_index=0,
            content="text",
            score=0.9,
            source_type="chunk",
        )
        with patch("engine.coordinator.collect_evidence", return_value=[ep]), \
             patch("engine.coordinator.synthesize_structured",
                   return_value=("native answer", [])), \
             patch("engine.coordinator.synthesize_with_llm",
                   new=AsyncMock(return_value=("bad answer",
                       [{"type": "document", "document": "FAKE_DOC.pdf",
                         "chunk_index": 99, "score": 0.5}], 20))), \
             patch("engine.coordinator._ollama_healthy", new=AsyncMock(return_value=True)):
            result = await coordinator.handle(
                "compare the system architecture across all documents",
                uuid4(),
            )

        assert result.method == "native_full"
        assert result.answer == "native answer"
        assert result.used_ollama is False

    @pytest.mark.asyncio
    async def test_boost_timeout_falls_back_to_native(self, coordinator):
        async def _slow(*a, **kw):
            await asyncio.sleep(100)
            return ("late answer", [], 0)

        with patch("engine.coordinator.collect_evidence", return_value=[]), \
             patch("engine.coordinator.synthesize_structured",
                   return_value=("native answer", [])), \
             patch("engine.coordinator.synthesize_with_llm", new=AsyncMock(side_effect=_slow)), \
             patch("engine.coordinator._ollama_healthy", new=AsyncMock(return_value=True)), \
             patch("core.config.settings.COORDINATOR_BOOST_TIMEOUT", 0):
            result = await coordinator.handle(
                "compare the system architecture across all documents",
                uuid4(),
            )

        assert result.method == "native_full"
        assert result.answer == "native answer"


class TestCitationGate:
    def test_entity_citations_always_pass(self):
        evidence = [
            EvidencePiece(
                document_id=uuid4(), document_name="doc.pdf", chunk_index=0,
                content="x", score=0.9, source_type="chunk",
            )
        ]
        citations = [{"type": "entity", "name": "FastAPI", "entity_type": "technology"}]
        assert _citations_resolve(citations, evidence) is True

    def test_valid_document_citation_passes(self):
        evidence = [
            EvidencePiece(
                document_id=uuid4(), document_name="report.pdf", chunk_index=1,
                content="x", score=0.9, source_type="chunk",
            )
        ]
        citations = [{"type": "document", "document": "report.pdf", "chunk_index": 1}]
        assert _citations_resolve(citations, evidence) is True

    def test_missing_document_citation_fails(self):
        evidence = [
            EvidencePiece(
                document_id=uuid4(), document_name="report.pdf", chunk_index=1,
                content="x", score=0.9, source_type="chunk",
            )
        ]
        citations = [{"type": "document", "document": "other.pdf", "chunk_index": 1}]
        assert _citations_resolve(citations, evidence) is False

    def test_empty_citations_pass(self):
        assert _citations_resolve([], []) is True
