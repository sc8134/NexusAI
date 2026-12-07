"""
Tests for Cross-Document Synthesis Service (Task 3).

Covers:
- Question classification
- Evidence collection and organization
- Structured synthesis (no LLM)
- LLM synthesis (mocked)
- Integration with unified retrieval
- 5 example multi-document questions
"""
import pytest
from dataclasses import dataclass, field
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from services.cross_doc_synthesis import (
    CrossDocumentSynthesisService,
    SynthesisConfig,
    QuestionType,
    EvidencePiece,
    SynthesizedAnswer,
    classify_question,
    extract_target_entities,
    collect_evidence,
    organize_evidence_by_document,
    synthesize_structured,
    _MULTI_DOC_KEYWORDS,
)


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


@dataclass
class MockGraphContext:
    entities: list[dict]
    relationships: list[dict]
    seed_entities: list[str]


@dataclass
class MockUnifiedContext:
    chunks: list[MockSearchResult]
    graph: MockGraphContext
    total_tokens: int
    citations: list[dict]


@dataclass
class MockUnifiedResponse:
    context: MockUnifiedContext
    query: str
    vector_latency_ms: float
    graph_latency_ms: float
    merge_latency_ms: float
    total_latency_ms: float


def make_mock_unified_response(chunks_data, graph_entities, graph_relationships, seed_entities):
    """Helper to create a mock unified response."""
    chunks = []
    for i, (doc_name, content, score) in enumerate(chunks_data):
        doc = MockDocument(original_filename=doc_name)
        chunk = MockChunk(content=content, token_count=len(content)//4)
        chunks.append(MockSearchResult(chunk=chunk, document=doc, score=score, rank=i+1))

    graph = MockGraphContext(
        entities=graph_entities,
        relationships=graph_relationships,
        seed_entities=seed_entities,
    )

    context = MockUnifiedContext(
        chunks=chunks,
        graph=graph,
        total_tokens=1000,
        citations=[],
    )

    return MockUnifiedResponse(
        context=context,
        query="test",
        vector_latency_ms=50.0,
        graph_latency_ms=20.0,
        merge_latency_ms=10.0,
        total_latency_ms=80.0,
    )


# ── Question Classification Tests ────────────────────────────────────────────

class TestQuestionClassification:
    """Tests for question type classification."""

    def test_single_source_indicators(self):
        """Questions with single-doc indicators should be classified as single source."""
        queries = [
            "In this document, what does it say about Python?",
            "In the file on page 5, what is mentioned?",
            "This pdf contains what information?",
        ]
        for q in queries:
            qtype, conf = classify_question(q)
            assert qtype == QuestionType.SINGLE_SOURCE
            assert conf > 0.7

    def test_comparison_questions(self):
        """Comparison questions should be detected."""
        queries = [
            "Compare Python and JavaScript",
            "What's the difference between FastAPI and Flask?",
            "Docker vs Kubernetes: which is better?",
            "Contrast the two approaches",
        ]
        for q in queries:
            qtype, conf = classify_question(q)
            assert qtype == QuestionType.COMPARISON
            assert conf > 0.0

    def test_aggregation_questions(self):
        """Aggregation/summary questions should be detected."""
        queries = [
            "Summarize everything about authentication",
            "List all the technologies used",
            "What are all the projects mentioned?",
            "Give me an overview of the codebase",
        ]
        for q in queries:
            qtype, conf = classify_question(q)
            assert qtype == QuestionType.AGGREGATION
            assert conf > 0.0

    def test_relational_questions(self):
        """Relational/connection questions should be detected."""
        queries = [
            "How does authentication relate to authorization?",
            "What connects the frontend and backend?",
            "Show relationships between services",
            "How does A impact B?",
        ]
        for q in queries:
            qtype, conf = classify_question(q)
            assert qtype == QuestionType.RELATIONAL
            assert conf > 0.0

    def test_timeline_questions(self):
        """Timeline/chronological questions should be detected."""
        queries = [
            "When was this feature added?",
            "Show the timeline of changes",
            "History of the project",
            "Chronological order of events",
        ]
        for q in queries:
            qtype, conf = classify_question(q)
            assert qtype == QuestionType.TIMELINE
            assert conf > 0.0

    def test_default_single_source(self):
        """Unclear questions default to single source with low confidence."""
        qtype, conf = classify_question("What is the meaning of life?")
        assert qtype == QuestionType.SINGLE_SOURCE
        assert conf == 0.5


# ── Target Entity Extraction Tests ──────────────────────────────────────────

class TestTargetEntityExtraction:
    """Tests for extracting target entities from query and context."""

    def test_extract_from_graph_entities(self):
        """Should extract entities that appear in query."""
        graph_entities = [
            {"name": "FastAPI", "type": "technology"},
            {"name": "PostgreSQL", "type": "technology"},
            {"name": "Redis", "type": "technology"},
        ]
        chunks = []

        context = MockUnifiedContext(
            chunks=chunks,
            graph=MockGraphContext(entities=graph_entities, relationships=[], seed_entities=[]),
            total_tokens=100,
            citations=[],
        )

        entities = extract_target_entities("How does FastAPI work with PostgreSQL?", context)
        assert "FastAPI" in entities
        assert "PostgreSQL" in entities
        assert "Redis" not in entities

    def test_extract_from_chunks(self):
        """Should extract capitalized words from query that appear in chunks."""
        chunk = MockSearchResult(
            chunk=MockChunk(content="The NexusAI project uses FastAPI and PostgreSQL.", token_count=20),
            document=MockDocument(original_filename="doc1.pdf"),
            score=0.9,
            rank=1,
        )

        context = MockUnifiedContext(
            chunks=[chunk],
            graph=MockGraphContext(entities=[], relationships=[], seed_entities=[]),
            total_tokens=100,
            citations=[],
        )

        entities = extract_target_entities("Tell me about NexusAI and FastAPI", context)
        assert "NexusAI" in entities
        assert "FastAPI" in entities


# ── Evidence Collection Tests ──────────────────────────────────────────────

class TestEvidenceCollection:
    """Tests for collecting and organizing evidence."""

    def test_collect_evidence_from_chunks(self):
        """Should collect evidence from document chunks grouped by document."""
        chunks_data = [
            ("doc1.pdf", "Python is a language.", 0.9),
            ("doc1.pdf", "FastAPI is a framework.", 0.8),
            ("doc2.pdf", "PostgreSQL is a database.", 0.85),
        ]
        graph_entities = [
            {"id": "e1", "name": "Python", "type": "technology", "confidence": 0.9},
        ]
        graph_relationships = []

        resp = make_mock_unified_response(chunks_data, graph_entities, graph_relationships, ["Python"])

        evidence = collect_evidence(resp, max_per_doc=2)

        # Should have 3 chunk pieces + 1 entity piece
        chunk_pieces = [e for e in evidence if e.source_type == "chunk"]
        entity_pieces = [e for e in evidence if e.source_type == "entity"]

        assert len(chunk_pieces) == 3
        assert len(entity_pieces) == 1

        # Check document grouping
        doc1_pieces = [e for e in chunk_pieces if e.document_name == "doc1.pdf"]
        doc2_pieces = [e for e in chunk_pieces if e.document_name == "doc2.pdf"]
        assert len(doc1_pieces) == 2
        assert len(doc2_pieces) == 1

    def test_organize_by_document(self):
        """Should group evidence by document name."""
        evidence = [
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=0, content="A", score=0.9, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=1, content="B", score=0.8, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc2.pdf", chunk_index=0, content="C", score=0.7, source_type="chunk"),
        ]

        by_doc = organize_evidence_by_document(evidence)
        assert len(by_doc) == 2
        assert len(by_doc["doc1.pdf"]) == 2
        assert len(by_doc["doc2.pdf"]) == 1


# ── Structured Synthesis Tests ────────────────────────────────────────────

class TestStructuredSynthesis:
    """Tests for native (no-LLM) synthesis."""

    def test_comparison_synthesis(self):
        """Comparison synthesis should show side-by-side."""
        evidence = [
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=0, content="Python is great for data science.", score=0.9, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc2.pdf", chunk_index=0, content="JavaScript is great for web.", score=0.8, source_type="chunk"),
        ]

        answer, citations = synthesize_structured(
            query="Compare Python and JavaScript",
            question_type=QuestionType.COMPARISON,
            evidence=evidence,
            target_entities=["Python", "JavaScript"],
        )

        assert "Comparison" in answer
        assert "doc1.pdf" in answer
        assert "doc2.pdf" in answer
        assert "Python" in answer
        assert "JavaScript" in answer
        assert len(citations) == 2

    def test_aggregation_synthesis(self):
        """Aggregation should combine info from all sources."""
        evidence = [
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=0, content="Uses Python.", score=0.9, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc2.pdf", chunk_index=0, content="Uses PostgreSQL.", score=0.8, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc3.pdf", chunk_index=0, content="Uses Redis.", score=0.7, source_type="chunk"),
        ]

        answer, citations = synthesize_structured(
            query="What technologies are used?",
            question_type=QuestionType.AGGREGATION,
            evidence=evidence,
            target_entities=[],
        )

        assert "Aggregated" in answer
        assert "doc1.pdf" in answer
        assert "doc2.pdf" in answer
        assert "doc3.pdf" in answer
        assert len(citations) == 3

    def test_relational_synthesis(self):
        """Relational should prioritize graph relationships."""
        evidence = [
            EvidencePiece(document_id=uuid4(), document_name="Knowledge Graph", chunk_index=-1, content="User --works_at--> Company", score=0.9, source_type="entity", entity_name="User->Company", entity_type="relationship"),
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=0, content="User works at Company.", score=0.8, source_type="chunk"),
        ]

        answer, citations = synthesize_structured(
            query="How does User relate to Company?",
            question_type=QuestionType.RELATIONAL,
            evidence=evidence,
            target_entities=["User", "Company"],
        )

        assert "Relationships" in answer
        assert "Knowledge Graph" in answer
        assert "works_at" in answer

    def test_timeline_synthesis(self):
        """Timeline should present chronologically."""
        evidence = [
            EvidencePiece(document_id=uuid4(), document_name="doc1.pdf", chunk_index=0, content="2023: Project started.", score=0.9, source_type="chunk"),
            EvidencePiece(document_id=uuid4(), document_name="doc2.pdf", chunk_index=0, content="2024: Project launched.", score=0.8, source_type="chunk"),
        ]

        answer, citations = synthesize_structured(
            query="When did the project start and launch?",
            question_type=QuestionType.TIMELINE,
            evidence=evidence,
            target_entities=[],
        )

        assert "Timeline" in answer
        assert "2023" in answer
        assert "2024" in answer

    def test_no_evidence_returns_clear_answer(self):
        answer, citations = synthesize_structured(
            query="What does this workspace say about authentication?",
            question_type=QuestionType.SINGLE_SOURCE,
            evidence=[],
            target_entities=[],
        )

        assert "couldn't find supporting information" in answer
        assert citations == []


# ── CrossDocumentSynthesisService Tests ─────────────────────────────────────

class TestCrossDocumentSynthesisService:
    """Tests for the main synthesis service."""

    @pytest.fixture
    def mock_unified_retrieval(self):
        """Create mock unified retrieval service."""
        service = MagicMock()
        service.retrieve = AsyncMock()
        return service

    @pytest.fixture
    def mock_llm_service(self):
        """Create mock LLM service."""
        service = MagicMock()
        service.health_check = AsyncMock(return_value={"healthy": True})
        service.chat = AsyncMock()
        return service

    @pytest.fixture
    def synthesis_service(self, mock_unified_retrieval, mock_llm_service):
        """Create synthesis service with mocks."""
        return CrossDocumentSynthesisService(
            unified_retrieval=mock_unified_retrieval,
            llm_service=mock_llm_service,
        )

    @pytest.fixture
    def workspace_id(self):
        return uuid4()

    @pytest.fixture
    def sample_unified_response(self, workspace_id):
        """Create a rich mock unified response."""
        chunks_data = [
            ("auth.pdf", "Authentication uses JWT tokens with OAuth2.", 0.9),
            ("auth.pdf", "Refresh tokens are rotated daily.", 0.85),
            ("api.pdf", "API endpoints require valid access tokens.", 0.88),
            ("api.pdf", "Rate limiting is 100 requests/minute.", 0.8),
            ("db.pdf", "User credentials stored in PostgreSQL.", 0.75),
        ]
        graph_entities = [
            {"id": "e1", "name": "JWT", "type": "technology", "confidence": 0.95, "frequency": 10},
            {"id": "e2", "name": "OAuth2", "type": "technology", "confidence": 0.9, "frequency": 8},
            {"id": "e3", "name": "PostgreSQL", "type": "technology", "confidence": 0.85, "frequency": 6},
        ]
        graph_relationships = [
            {"source": "e1", "target": "e2", "type": "uses", "confidence": 0.9, "weight": 1.0},
        ]
        seed_entities = ["JWT", "OAuth2"]

        return make_mock_unified_response(chunks_data, graph_entities, graph_relationships, seed_entities)

    @pytest.mark.asyncio
    async def test_llm_synthesis_path(self, synthesis_service, mock_unified_retrieval, mock_llm_service, workspace_id, sample_unified_response):
        """Test LLM-based synthesis when LLM is available."""
        mock_unified_retrieval.retrieve.return_value = sample_unified_response

        # Mock LLM response
        mock_response = MagicMock()
        mock_response.content = "**Synthesized Answer:** The system uses JWT tokens with OAuth2 for authentication. [Document: auth.pdf, Chunk: 0] API endpoints validate these tokens. [Document: api.pdf, Chunk: 0] User credentials are stored in PostgreSQL. [Document: db.pdf, Chunk: 0]"
        mock_response.tokens_prompt = 500
        mock_response.tokens_completion = 200
        mock_llm_service.chat.return_value = mock_response

        config = SynthesisConfig(enable_llm_synthesis=True)

        result = await synthesis_service.synthesize(
            query="How does authentication work across the system?",
            workspace_id=workspace_id,
            config=config,
        )

        assert isinstance(result, SynthesizedAnswer)
        assert result.synthesis_method == "llm"
        assert "JWT" in result.answer
        assert "OAuth2" in result.answer
        assert "PostgreSQL" in result.answer
        assert len(result.citations) > 0
        assert result.tokens_used > 0

    @pytest.mark.asyncio
    async def test_native_fallback_when_no_llm(self, synthesis_service, mock_unified_retrieval, mock_llm_service, workspace_id, sample_unified_response):
        """Native synthesis remains available when Ollama is unavailable."""
        mock_unified_retrieval.retrieve.return_value = sample_unified_response
        mock_llm_service.health_check.return_value = {"healthy": False}

        config = SynthesisConfig(enable_llm_synthesis=True)

        result = await synthesis_service.synthesize(
            query="What technologies are used for authentication?",
            workspace_id=workspace_id,
            config=config,
        )

        assert result.synthesis_method == "native"
        assert len(result.answer) > 0
        assert len(result.citations) > 0

    @pytest.mark.asyncio
    async def test_single_source_uses_native_engine_without_checking_ollama(
        self, synthesis_service, mock_unified_retrieval, mock_llm_service,
        workspace_id, sample_unified_response,
    ):
        mock_unified_retrieval.retrieve.return_value = sample_unified_response

        result = await synthesis_service.synthesize(
            query="How does JWT work?",
            workspace_id=workspace_id,
        )

        assert result.synthesis_method == "native"
        assert result.question_type == QuestionType.RELATIONAL
        mock_llm_service.health_check.assert_not_awaited()
        mock_llm_service.chat.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_failed_optional_llm_generation_falls_back_to_native(
        self, synthesis_service, mock_unified_retrieval, mock_llm_service,
        workspace_id, sample_unified_response,
    ):
        mock_unified_retrieval.retrieve.return_value = sample_unified_response
        mock_llm_service.health_check.return_value = {"healthy": True}
        mock_llm_service.chat.side_effect = RuntimeError("Ollama stopped")

        result = await synthesis_service.synthesize(
            query="How does authentication work across the system?",
            workspace_id=workspace_id,
        )

        assert result.synthesis_method == "native"
        assert "JWT" in result.answer
        assert result.citations

    @pytest.mark.asyncio
    async def test_native_stream_does_not_require_ollama(
        self, synthesis_service, mock_unified_retrieval, mock_llm_service,
        workspace_id, sample_unified_response,
    ):
        mock_unified_retrieval.retrieve.return_value = sample_unified_response

        events = [
            event async for event in synthesis_service.stream_synthesize(
                query="What does JWT do?",
                workspace_id=workspace_id,
            )
        ]

        assert len(events) == 1
        assert events[0]["done"] is True
        assert events[0]["synthesis_method"] == "native"
        mock_llm_service.health_check.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_question_type_detection(self, synthesis_service, mock_unified_retrieval, mock_llm_service, workspace_id, sample_unified_response):
        """Test that question type is correctly detected and used."""
        mock_unified_retrieval.retrieve.return_value = sample_unified_response
        mock_llm_service.health_check.return_value = {"healthy": False}

        # Comparison question
        result = await synthesis_service.synthesize(
            query="Compare JWT and OAuth2 for authentication",
            workspace_id=workspace_id,
        )
        assert result.question_type == QuestionType.COMPARISON

        # Aggregation question
        result = await synthesis_service.synthesize(
            query="List all authentication technologies used",
            workspace_id=workspace_id,
        )
        assert result.question_type == QuestionType.AGGREGATION

    @pytest.mark.asyncio
    async def test_evidence_collection_multi_document(self, synthesis_service, mock_unified_retrieval, workspace_id, sample_unified_response):
        """Test that evidence is collected from multiple documents."""
        mock_unified_retrieval.retrieve.return_value = sample_unified_response

        config = SynthesisConfig(max_chunks_per_doc=2, max_total_chunks=10)

        result = await synthesis_service.synthesize(
            query="How does authentication work?",
            workspace_id=workspace_id,
            config=config,
        )

        # Should have evidence from at least 3 documents (auth.pdf, api.pdf, db.pdf) + KG
        doc_names = set(e.document_name for e in result.evidence if e.source_type == "chunk")
        assert len(doc_names) >= 3
        assert "auth.pdf" in doc_names
        assert "api.pdf" in doc_names
        assert "db.pdf" in doc_names


# ── Integration Examples: 5 Multi-Document Questions ───────────────────────

class TestMultiDocumentExamples:
    """
    Five concrete examples where cross-document synthesis beats single-document retrieval.
    """

    @pytest.fixture
    def rich_unified_response(self):
        """Create a rich mock response simulating real multi-doc corpus."""
        chunks_data = [
            # Document 1: Architecture
            ("architecture.md", "The system follows a microservices architecture with API Gateway.", 0.95),
            ("architecture.md", "Services communicate via gRPC and async message queues.", 0.9),
            ("architecture.md", "Each service owns its database - no shared databases.", 0.85),

            # Document 2: Auth Service
            ("auth_service.md", "Auth service handles JWT issuance and validation.", 0.95),
            ("auth_service.md", "Uses OAuth2 with PKCE for public clients.", 0.9),
            ("auth_service.md", "Tokens expire in 15 minutes, refresh tokens rotate.", 0.85),

            # Document 3: API Gateway
            ("api_gateway.md", "API Gateway routes requests to appropriate services.", 0.95),
            ("api_gateway.md", "Validates JWT tokens before forwarding.", 0.9),
            ("api_gateway.md", "Rate limits: 1000 req/min per client.", 0.85),

            # Document 3: Database
            ("database.md", "PostgreSQL stores user accounts and credentials.", 0.9),
            ("database.md", "Redis caches session data and rate limit counters.", 0.85),

            # Document 4: Deployment
            ("deployment.md", "Services deployed on Kubernetes with Helm charts.", 0.9),
            ("deployment.md", "Uses ArgoCD for GitOps deployments.", 0.85),
        ]
        graph_entities = [
            {"id": "e1", "name": "API Gateway", "type": "project", "confidence": 0.95, "frequency": 15},
            {"id": "e2", "name": "Auth Service", "type": "project", "confidence": 0.95, "frequency": 12},
            {"id": "e3", "name": "PostgreSQL", "type": "technology", "confidence": 0.9, "frequency": 10},
            {"id": "e4", "name": "Redis", "type": "technology", "confidence": 0.9, "frequency": 8},
            {"id": "e5", "name": "Kubernetes", "type": "technology", "confidence": 0.9, "frequency": 10},
            {"id": "e6", "name": "JWT", "type": "technology", "confidence": 0.95, "frequency": 20},
            {"id": "e7", "name": "OAuth2", "type": "technology", "confidence": 0.9, "frequency": 15},
        ]
        graph_relationships = [
            {"source": "e1", "target": "e2", "type": "uses", "confidence": 0.95, "weight": 1.0},
            {"source": "e2", "target": "e6", "type": "uses", "confidence": 0.95, "weight": 1.0},
            {"source": "e2", "target": "e7", "type": "uses", "confidence": 0.9, "weight": 1.0},
            {"source": "e2", "target": "e3", "type": "uses", "confidence": 0.85, "weight": 0.9},
            {"source": "e1", "target": "e4", "type": "uses", "confidence": 0.85, "weight": 0.9},
            {"source": "e5", "target": "e1", "type": "part_of", "confidence": 0.9, "weight": 1.0},
        ]
        seed_entities = ["API Gateway", "Auth Service", "JWT"]

        return make_mock_unified_response(chunks_data, graph_entities, graph_relationships, seed_entities)

    @pytest.fixture
    def synthesis_service_mock(self, rich_unified_response):
        """Create synthesis service with mocked unified retrieval."""
        mock_unified = MagicMock()
        mock_unified.retrieve = AsyncMock(return_value=rich_unified_response)

        mock_llm = MagicMock()
        mock_llm.health_check = AsyncMock(return_value={"healthy": False})  # Use structured

        return CrossDocumentSynthesisService(
            unified_retrieval=mock_unified,
            llm_service=mock_llm,
        )

    @pytest.mark.asyncio
    async def test_example_1_architecture_overview(self, synthesis_service_mock):
        """
        Q: "How does the system architecture work end-to-end?"
        Needs: architecture.md + api_gateway.md + auth_service.md + deployment.md
        """
        result = await synthesis_service_mock.synthesize(
            query="How does the system architecture work end-to-end?",
            workspace_id=uuid4(),
        )

        # Can be relational (how things work) or aggregation (overview)
        assert result.question_type in (QuestionType.RELATIONAL, QuestionType.AGGREGATION)
        assert "microservices" in result.answer.lower()
        assert "api gateway" in result.answer.lower()
        assert "auth service" in result.answer.lower()
        assert "kubernetes" in result.answer.lower()
        # Should cite multiple documents
        doc_citations = [c for c in result.citations if c["type"] == "document"]
        assert len(doc_citations) >= 3

    @pytest.mark.asyncio
    async def test_example_2_auth_flow_comparison(self, synthesis_service_mock):
        """
        Q: "Compare how authentication works in the API Gateway vs Auth Service"
        Needs: auth_service.md + api_gateway.md
        """
        result = await synthesis_service_mock.synthesize(
            query="Compare how authentication works in the API Gateway vs Auth Service",
            workspace_id=uuid4(),
        )

        assert result.question_type == QuestionType.COMPARISON
        assert "api gateway" in result.answer.lower()
        assert "auth service" in result.answer.lower()
        assert "jwt" in result.answer.lower()

    @pytest.mark.asyncio
    async def test_example_3_tech_stack_aggregation(self, synthesis_service_mock):
        """
        Q: "What technologies are used across the entire stack?"
        Needs: All documents
        """
        result = await synthesis_service_mock.synthesize(
            query="What technologies are used across the entire stack?",
            workspace_id=uuid4(),
        )

        assert result.question_type == QuestionType.AGGREGATION
        # Should mention multiple technologies
        techs = ["postgresql", "redis", "kubernetes", "jwt", "oauth2", "grpc", "helm", "argocd"]
        mentioned = sum(1 for t in techs if t in result.answer.lower())
        assert mentioned >= 5  # At least 5 technologies mentioned

    @pytest.mark.asyncio
    async def test_example_4_auth_data_flow(self, synthesis_service_mock):
        """
        Q: "How does authentication data flow from client to database?"
        Needs: auth_service.md + api_gateway.md + database.md + KG relationships
        """
        result = await synthesis_service_mock.synthesize(
            query="How does authentication data flow from client to database?",
            workspace_id=uuid4(),
        )

        assert result.question_type in (QuestionType.RELATIONAL, QuestionType.AGGREGATION)
        # Should trace the flow
        assert "jwt" in result.answer.lower()
        assert "postgresql" in result.answer.lower() or "database" in result.answer.lower()
        # Should cite KG relationships
        entity_citations = [c for c in result.citations if c["type"] == "entity"]
        assert len(entity_citations) > 0

    @pytest.mark.asyncio
    async def test_example_5_deployment_timeline(self, synthesis_service_mock):
        """
        Q: "What's the deployment pipeline and how has it evolved?"
        Needs: deployment.md + architecture.md
        """
        result = await synthesis_service_mock.synthesize(
            query="What's the deployment pipeline and how has it evolved?",
            workspace_id=uuid4(),
        )

        assert result.question_type in (QuestionType.TIMELINE, QuestionType.AGGREGATION)
        assert "kubernetes" in result.answer.lower()
        assert "helm" in result.answer.lower() or "argocd" in result.answer.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])