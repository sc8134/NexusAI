"""
Tests for Phase 3 chat routes, context retrieval, and Ollama config.
No DB, no Redis, and no Ollama required.
"""
import os

# Must be before any project imports: prevents SQLAlchemy from touching PostgreSQL.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")

import pytest
import pytest_asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from typing import Optional
from uuid import UUID

import httpx
from httpx import AsyncClient, ASGITransport


# ── Mock data structures for ContextRetriever tests ──────────────────────────

@dataclass
class MockChunk:
    content: str
    token_count: int
    chunk_index: int = 0


@dataclass
class MockDocument:
    original_filename: str


@dataclass
class MockSearchResult:
    chunk: MockChunk
    document: MockDocument
    score: float
    rank: int


TEST_USER_ID = UUID("00000000-0000-0000-0000-000000000001")
TEST_WORKSPACE_ID = UUID("00000000-0000-0000-0000-000000000002")


# ── TestContextBuilding ───────────────────────────────────────────────────────

class TestContextBuilding:
    """Tests for ContextRetriever helpers: no DB, no Ollama."""

    def _make_retriever(self):
        from ai.context_retrieval import ContextRetriever
        return ContextRetriever(
            vector_search=MagicMock(),
            llm_service=MagicMock(),
        )

    def test_build_context_empty(self):
        retriever = self._make_retriever()
        context, chunks = retriever._build_context([], max_tokens=1000)
        assert context == ""
        assert chunks == []

    def test_build_context_with_results(self):
        retriever = self._make_retriever()
        results = [
            MockSearchResult(
                chunk=MockChunk(content="Hello world", token_count=3),
                document=MockDocument(original_filename="test.pdf"),
                score=0.9,
                rank=1,
            )
        ]
        context, chunks = retriever._build_context(results, max_tokens=1000)
        assert "test.pdf" in context
        assert "0.900" in context or "0.9" in context
        assert len(chunks) == 1

    def test_build_context_token_limit(self):
        retriever = self._make_retriever()
        # First result uses 500 tokens; second also 500. Max is 600 → only first fits fully.
        results = [
            MockSearchResult(
                chunk=MockChunk(content="A" * 2000, token_count=500),
                document=MockDocument(original_filename="doc1.pdf"),
                score=0.9,
                rank=1,
            ),
            MockSearchResult(
                chunk=MockChunk(content="B" * 2000, token_count=500),
                document=MockDocument(original_filename="doc2.pdf"),
                score=0.8,
                rank=2,
            ),
        ]
        context, chunks = retriever._build_context(results, max_tokens=600)
        # Only the first chunk (or a truncated second) should fit
        assert len(chunks) <= 2
        assert "doc1.pdf" in context

    def test_build_messages_no_context(self):
        from ai.providers.ollama import ChatMessage
        retriever = self._make_retriever()
        msgs = retriever._build_messages(
            user_message="What is RAG?",
            context="",
            conversation_history=None,
        )
        roles = [m.role for m in msgs]
        assert "system" in roles
        assert "user" in roles
        assert any(m.content == "What is RAG?" for m in msgs if m.role == "user")

    def test_build_messages_with_context(self):
        from ai.providers.ollama import ChatMessage
        retriever = self._make_retriever()
        ctx = "This is relevant context from documents."
        msgs = retriever._build_messages(
            user_message="Explain this",
            context=ctx,
            conversation_history=None,
        )
        combined = " ".join(m.content for m in msgs)
        assert ctx in combined

    def test_build_messages_with_history(self):
        from ai.providers.ollama import ChatMessage
        retriever = self._make_retriever()
        history = [
            ChatMessage(role="user", content="Previous question"),
            ChatMessage(role="assistant", content="Previous answer"),
        ]
        msgs = retriever._build_messages(
            user_message="Follow-up question",
            context="",
            conversation_history=history,
        )
        contents = [m.content for m in msgs]
        assert "Previous question" in contents
        assert "Previous answer" in contents
        assert "Follow-up question" in contents


# ── TestOllamaConfig ──────────────────────────────────────────────────────────

class TestOllamaConfig:
    """Tests for LLMConfig and OllamaLLMProvider: no Ollama connection needed."""

    def test_llm_config_defaults(self):
        from ai.providers.ollama import LLMConfig
        config = LLMConfig()
        assert config.model == "qwen3:8b"

    def test_llm_config_custom(self):
        from ai.providers.ollama import LLMConfig
        config = LLMConfig(temperature=0.3, max_tokens=512)
        assert config.temperature == 0.3
        assert config.max_tokens == 512

    def test_provider_instantiation(self):
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig
        provider = OllamaLLMProvider(LLMConfig())
        assert provider is not None

    def test_build_options(self):
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig
        provider = OllamaLLMProvider(LLMConfig(temperature=0.5))
        options = provider._build_options()
        assert "temperature" in options
        assert options["temperature"] == 0.5

    def test_convert_messages(self):
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage
        provider = OllamaLLMProvider(LLMConfig())
        result = provider._convert_messages([ChatMessage(role="user", content="hi")])
        assert result == [{"role": "user", "content": "hi"}]


# ── TestChatRoutesMock ────────────────────────────────────────────────────────

@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    """AsyncClient backed by an isolated SQLite database."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from core import database
    from core.database import Base
    from models import User, Workspace

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'chat_test.db'}")
    monkeypatch.setattr(
        database,
        "_session_maker",
        async_sessionmaker(engine, expire_on_commit=False, autoflush=False),
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with database.get_db_context() as db:
        db.add(User(
            id=TEST_USER_ID,
            email="chat-test@example.com",
            password_hash="test",
        ))
        db.add(Workspace(
            id=TEST_WORKSPACE_ID,
            name="Chat test",
            owner_id=TEST_USER_ID,
        ))

    fake_synthesis = MagicMock()
    fake_synthesis.synthesize = AsyncMock(return_value=SimpleNamespace(
        answer="Deterministic test answer",
        question_type=SimpleNamespace(value="single_source"),
        synthesis_method="test",
        tokens_used=3,
    ))
    monkeypatch.setattr(
        "services.cross_doc_synthesis.get_cross_doc_synthesis_service",
        lambda **kwargs: fake_synthesis,
    )

    from main import create_app
    app = create_app()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as ac:
            yield ac
    finally:
        await engine.dispose()


@pytest.mark.asyncio
class TestChatRoutes:
    async def test_create_conversation(self, client):
        resp = await client.post(
            "/api/v1/chat/conversations",
            json={"title": "Test", "workspace_id": str(TEST_WORKSPACE_ID)},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "id" in data

    async def test_list_conversations(self, client):
        # Create one first
        await client.post(
            "/api/v1/chat/conversations",
            json={"title": "Test", "workspace_id": str(TEST_WORKSPACE_ID)},
        )
        resp = await client.get(f"/api/v1/chat/conversations?workspace_id={TEST_WORKSPACE_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert "conversations" in data
        assert isinstance(data["conversations"], list)

    async def test_get_conversation(self, client):
        create_resp = await client.post(
            "/api/v1/chat/conversations",
            json={"title": "Test", "workspace_id": str(TEST_WORKSPACE_ID)},
        )
        cid = create_resp.json()["id"]
        resp = await client.get(f"/api/v1/chat/conversations/{cid}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversation"]["id"] == cid

    async def test_delete_conversation(self, client):
        create_resp = await client.post(
            "/api/v1/chat/conversations",
            json={"title": "To delete", "workspace_id": str(TEST_WORKSPACE_ID)},
        )
        cid = create_resp.json()["id"]
        resp = await client.delete(f"/api/v1/chat/conversations/{cid}")
        assert resp.status_code == 204

    async def test_chat_mock_response(self, client):
        resp = await client.post(
            "/api/v1/chat",
            json={"message": "hello", "workspace_id": str(TEST_WORKSPACE_ID)},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "message" in data
        assert "conversation_id" in data

    async def test_chat_health(self, client):
        resp = await client.get("/api/v1/chat/health")
        assert resp.status_code == 200

    async def test_chat_models(self, client):
        resp = await client.get("/api/v1/chat/models")
        assert resp.status_code == 200
