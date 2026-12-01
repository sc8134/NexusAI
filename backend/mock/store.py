"""
In-memory mock data store for development.

No database, Redis, or Ollama required.
Swap this out when real infrastructure is wired up.
"""
from datetime import datetime, timezone
from uuid import uuid4

_now = datetime.now(timezone.utc).isoformat()

# ── Workspaces ────────────────────────────────────────────────────────────────
workspaces: dict[str, dict] = {
    "ws-1": {
        "id": "ws-1",
        "name": "AI Research",
        "description": "Papers, notes and ideas on machine learning and LLMs.",
        "owner_id": "dev-user",
        "is_active": True,
        "settings": {},
        "created_at": _now,
        "updated_at": _now,
        "member_count": 1,
        "document_count": 3,
    },
    "ws-2": {
        "id": "ws-2",
        "name": "Project Nexus",
        "description": "Design docs, specs and architecture notes for NexusAI.",
        "owner_id": "dev-user",
        "is_active": True,
        "settings": {},
        "created_at": _now,
        "updated_at": _now,
        "member_count": 1,
        "document_count": 5,
    },
    "ws-3": {
        "id": "ws-3",
        "name": "Personal Notes",
        "description": None,
        "owner_id": "dev-user",
        "is_active": True,
        "settings": {},
        "created_at": _now,
        "updated_at": _now,
        "member_count": 1,
        "document_count": 1,
    },
}

# ── Documents ─────────────────────────────────────────────────────────────────
documents: dict[str, dict] = {
    "doc-1": {
        "id": "doc-1",
        "workspace_id": "ws-1",
        "filename": "attention-is-all-you-need.pdf",
        "original_filename": "Attention Is All You Need.pdf",
        "file_type": "pdf",
        "mime_type": "application/pdf",
        "file_size": 2_457_600,
        "file_hash": "abc123",
        "storage_path": "/mock/doc-1.pdf",
        "status": "indexed",
        "error_message": None,
        "metadata": {"page_count": 15, "word_count": 8200},
        "chunk_count": 42,
        "created_at": _now,
        "updated_at": _now,
        "processed_at": _now,
    },
    "doc-2": {
        "id": "doc-2",
        "workspace_id": "ws-1",
        "filename": "gpt4-technical-report.pdf",
        "original_filename": "GPT-4 Technical Report.pdf",
        "file_type": "pdf",
        "mime_type": "application/pdf",
        "file_size": 1_843_200,
        "file_hash": "def456",
        "storage_path": "/mock/doc-2.pdf",
        "status": "indexed",
        "error_message": None,
        "metadata": {"page_count": 100, "word_count": 42000},
        "chunk_count": 180,
        "created_at": _now,
        "updated_at": _now,
        "processed_at": _now,
    },
    "doc-3": {
        "id": "doc-3",
        "workspace_id": "ws-1",
        "filename": "rag-survey.md",
        "original_filename": "RAG Survey.md",
        "file_type": "md",
        "mime_type": "text/markdown",
        "file_size": 51_200,
        "file_hash": "ghi789",
        "storage_path": "/mock/doc-3.md",
        "status": "processing",
        "error_message": None,
        "metadata": {},
        "chunk_count": 0,
        "created_at": _now,
        "updated_at": _now,
        "processed_at": None,
    },
    "doc-4": {
        "id": "doc-4",
        "workspace_id": "ws-2",
        "filename": "nexus-architecture.md",
        "original_filename": "NexusAI Architecture.md",
        "file_type": "md",
        "mime_type": "text/markdown",
        "file_size": 24_576,
        "file_hash": "jkl012",
        "storage_path": "/mock/doc-4.md",
        "status": "indexed",
        "error_message": None,
        "metadata": {"word_count": 3200},
        "chunk_count": 18,
        "created_at": _now,
        "updated_at": _now,
        "processed_at": _now,
    },
    "doc-5": {
        "id": "doc-5",
        "workspace_id": "ws-3",
        "filename": "todo.txt",
        "original_filename": "todo.txt",
        "file_type": "txt",
        "mime_type": "text/plain",
        "file_size": 1_024,
        "file_hash": "mno345",
        "storage_path": "/mock/doc-5.txt",
        "status": "failed",
        "error_message": "Mock: processing skipped in dev mode",
        "metadata": {},
        "chunk_count": 0,
        "created_at": _now,
        "updated_at": _now,
        "processed_at": None,
    },
}

# ── Search results ────────────────────────────────────────────────────────────
# ── Conversations (Phase 3 chat) ──────────────────────────────────────────────
conversations: dict[str, dict] = {}
messages: dict[str, list] = {}

MOCK_SEARCH_RESULTS = [
    {
        "chunk_id": "chunk-1",
        "document_id": "doc-1",
        "document_filename": "Attention Is All You Need.pdf",
        "content": "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.",
        "chunk_index": 0,
        "token_count": 48,
        "score": 0.94,
        "search_type": "hybrid",
        "rank": 1,
        "metadata": {},
    },
    {
        "chunk_id": "chunk-2",
        "document_id": "doc-2",
        "document_filename": "GPT-4 Technical Report.pdf",
        "content": "GPT-4 is a large multimodal model that can accept image and text inputs and produce text outputs. It exhibits human-level performance on various professional and academic benchmarks.",
        "chunk_index": 3,
        "token_count": 42,
        "score": 0.87,
        "search_type": "hybrid",
        "rank": 2,
        "metadata": {},
    },
    {
        "chunk_id": "chunk-3",
        "document_id": "doc-4",
        "document_filename": "NexusAI Architecture.md",
        "content": "The Intelligence Engine is responsible for semantic retrieval, context building, and ranking. It uses pgvector for approximate nearest-neighbour search over chunk embeddings.",
        "chunk_index": 7,
        "token_count": 36,
        "score": 0.81,
        "search_type": "hybrid",
        "rank": 3,
        "metadata": {},
    },
]
