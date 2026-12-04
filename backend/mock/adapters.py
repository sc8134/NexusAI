"""
Mock adapter classes used when APP_MODE=mock.
These satisfy the same interface as the real services so callers
can use them without branching on every call site.
"""
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import UUID


@dataclass
class MockSearchResult:
    chunk_id: str = "mock-chunk"
    document_id: str = "mock-doc"
    document_filename: str = "mock.pdf"
    content: str = ""
    chunk_index: int = 0
    token_count: int = 0
    score: float = 0.0
    search_type: str = "mock"
    rank: int = 1
    metadata: dict = field(default_factory=dict)


@dataclass
class MockSearchResponse:
    results: list = field(default_factory=list)
    total_found: int = 0
    query: str = ""
    search_type: str = "mock"
    latency_ms: float = 0.0
    embedding_latency_ms: float = 0.0


class MockVectorSearch:
    """Returns empty search results — no pgvector required."""

    async def search(self, query: str, workspace_id: Any = None, **kwargs) -> MockSearchResponse:
        return MockSearchResponse(query=query)

    async def health_check(self) -> dict:
        return {"healthy": True, "mode": "mock"}


@dataclass
class MockProcessingResult:
    document_id: str = "mock-doc"
    status: str = "indexed"
    chunk_count: int = 0
    message: str = "Mock processing — no real work done"


class MockDocumentProcessor:
    """Returns mock processing status without touching the filesystem or DB."""

    async def process(self, document_id: str, **kwargs) -> MockProcessingResult:
        return MockProcessingResult(document_id=document_id)

    async def health_check(self) -> dict:
        return {"healthy": True, "mode": "mock"}


@dataclass
class MockEmbeddingResult:
    embeddings: list = field(default_factory=lambda: [[0.0] * 768])
    model: str = "mock"
    dimensions: int = 768


class MockEmbeddingService:
    """Returns zero vectors — no Ollama required."""

    async def embed(self, texts: list[str], **kwargs) -> MockEmbeddingResult:
        return MockEmbeddingResult(embeddings=[[0.0] * 768] * len(texts))

    async def health_check(self) -> dict:
        return {"healthy": True, "mode": "mock"}
