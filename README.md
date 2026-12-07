# NexusAI
> **Personal Intelligence Operating System**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![pgvector](https://img.shields.io/badge/pgvector-0.5-336791?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Ollama](https://img.shields.io/badge/Ollama-Local_AI-black)](https://ollama.com)
[![Tests](https://img.shields.io/badge/Tests-100%20passing-brightgreen)](#testing)
[![License](https://img.shields.io/badge/License-Proprietary-red.svg)](#)

---

## What is NexusAI?

NexusAI is a fully local, privacy-first Personal Intelligence Operating System. It turns your documents, code repositories, and knowledge into an intelligent, searchable, AI-powered workspace - with no cloud, no external APIs, and no data leaving your machine.

Upload documents, search them, chat with your knowledge, explore code repositories, discover entity relationships, and sync local folders. Nexus's native keyword, graph, and grounded-synthesis engine works without Ollama; Ollama is an optional enhancement for vector search and complex generation.

---

## Core Philosophy

| Principle | Description |
|-----------|-------------|
| Local First | Native retrieval and reasoning run on your hardware; Ollama is optional |
| Privacy First | No data leaves your machine |
| Cost Free | No OpenAI, Gemini, or Anthropic keys required |
| Intelligence First | Built to understand, not just store |
| Production Grade | Clean architecture, fully tested, maintainable |

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, D3.js |
| Backend | FastAPI, Python 3.11+, SQLAlchemy 2.0, Alembic, Pydantic v2 |
| Database | PostgreSQL 16 + pgvector (HNSW index for fast similarity search) |
| Cache / Queue | Redis 7 + ARQ (async background workers) |
| AI / Embeddings | Native graph + keyword engine; optional Ollama embeddings and LLM synthesis |
| Search | Native keyword + graph retrieval; optional vector search with RRF fusion |
| Infrastructure | Docker, Docker Compose |

---

## Build Roadmap

### Phase 1 - Foundation
**Status: Complete**

- JWT authentication with HttpOnly cookies, bcrypt password hashing
- Multi-tenant workspace management with role-based access (owner, admin, member, viewer)
- File upload with SHA-256 deduplication and local disk storage
- PostgreSQL schema with Alembic migrations and async SQLAlchemy 2.0
- Dual-mode architecture: `APP_MODE=mock` (no infrastructure needed) or `APP_MODE=real` (full PostgreSQL)

---

### Phase 2 - Knowledge Engine
**Status: Complete**

- Document parsing for PDF, DOCX, TXT, Markdown, CSV, and XLSX
- Four chunking strategies: recursive structure-aware, fixed-size, markdown-header, sentence-boundary
- Token counting via tiktoken (cl100k_base)
- Native document indexing (parse → chunk → store) works without an AI service
- Optional embedding generation via Ollama nomic-embed-text at 768 dimensions
- Optional pgvector storage with HNSW index for approximate nearest-neighbour search
- Native keyword retrieval; when enabled, semantic and keyword results fuse with Reciprocal Rank Fusion

---

### Phase 3 - AI Workspace
**Status: Complete**

- Native grounded synthesis for ordinary document questions, with source citations
- Optional Ollama LLM synthesis for complex questions (qwen3:8b, llama3, deepseek-r1, phi3, mistral)
- Streaming chat via Server-Sent Events, with native answers when Ollama is unavailable
- Persistent conversation history
- Source citations with document name and chunk number
- Graceful fallback when Ollama is offline

---

### Phase 4 - Repository Intelligence
**Status: Complete**

- Git repository registration and filesystem analysis
- Language statistics (file count, line count, percentage per language)
- File tree navigation up to depth 3
- Key file detection (README, package.json, Dockerfile, etc.)
- Recent git commit history
- Full-text code search across all source files
- Repository summary generation
- Python and TypeScript AST symbol extraction
- 11 API routes with dual-mode (DB-backed real mode, in-memory mock)
- Full repository management UI: list, add, clone, analyze, search, file tree

---

### Phase 5 - Desktop Companion
**Status: Complete**

- Local folder monitoring and background file indexing
- File system sync with NexusAI workspaces
- Desktop client registration with heartbeat
- Watched folder configuration with include/exclude patterns
- Sync item tracking with conflict detection
- Watch event logging (created, modified, deleted, moved)
- Sync progress tracking and statistics
- File storage service: saves uploaded files to disk with SHA-256 hash
- Real-mode DB wiring: all routes use PostgreSQL when available, fall back to mock on error
- `.env.example` with every variable documented

---

### Phase 6 - Knowledge Graph
**Status: Complete**

- Entity extraction from document chunks using rule-based patterns (no external NLP model required)
  - Proper nouns, acronyms, years, technology keywords, concept patterns
  - **New: PROJECT entity type** (e.g., NexusAI, FastAPI, React) alongside person, organization, technology, concept, date, topic
  - Case-insensitive deduplication with frequency counting
- **New: Semantic relationship types** - USES, DEPENDS_ON, CREATED_BY, PART_OF, RELATED_TO, WORKS_AT, LOCATED_IN, CO_OCCURS
- **New: Semantic relationship inference** - person+organization→WORKS_AT, technology+technology→DEPENDS_ON, organization+project→CREATED_BY, concept+project→PART_OF, etc.
- Co-occurrence relationship building between entities
- **New: Optional LLM extraction overlay** (Ollama) with graceful fallback
  - Structured JSON output with confidence scores
  - Merges with rule-based results (LLM wins on type/confidence)
  - Works entirely without LLM when Ollama unavailable
- **New: Incremental graph updates** - preserves frequency, updates confidence to max
- Full graph persistence: Entity, Relationship, EntityDocument tables (migration 006)
- Interactive D3 force-directed graph visualization
  - Zoom, pan, drag nodes, click to inspect
  - Filter by entity type and search by name
  - Color-coded by entity type (technology, concept, person, organization, project, etc.)
- API endpoints: build graph (incremental flag), get graph data, list entities (filterable), clear graph
- Works in mock mode with pre-seeded demo data; switches to real extraction with PostgreSQL

---

### Phase 7 - Unified Retrieval (Graph + Vectors)
**Status: Complete**

- **New: UnifiedRetrievalService** - single service combining vector search + knowledge graph traversal
  - Semantic/hybrid vector search with configurable search types
  - Seed entity detection from query terms
  - Multi-hop graph expansion (1-2 hops BFS from seed entities)
  - Weighted merging of document chunks + graph entities (configurable chunk_weight/graph_weight)
  - Graceful degradation when vector search or graph retrieval fails
- **New: Integrated into chat/RAG pipeline**
  - Chats now receive both document chunks AND graph entities/relationships as context
  - Unified citations preserving document name, chunk index, and entity references
  - Configurable graph expansion depth (default 2 hops) and entity limits
- API routes: integrated into existing `/chat` and `/chat/stream` endpoints

---

### Phase 8 - Cross-Document Synthesis
**Status: Complete**

- **New: CrossDocumentSynthesisService** - multi-document reasoning and synthesis
  - **Question classification** - detects 5 types: comparison, aggregation, relational, timeline, single-source
  - **Evidence collection** - retrieves and organizes chunks + graph entities by document
  - **Structured synthesis fallback** - template-based synthesis works without any LLM
  - **LLM synthesis** - higher quality synthesis when Ollama available (lower temperature for factual accuracy)
  - Graceful degradation chain: cross-doc LLM → unified retrieval + LLM → static fallback
- **Citation preservation** - unified citations for both document chunks and graph entities
- **New: 5 multi-document evaluation examples** demonstrating synthesis quality:
  1. Architecture overview (aggregation/relational) - synthesizes across 4+ docs
  2. Auth flow comparison (comparison) - contrasts API Gateway vs Auth Service
  3. Tech stack aggregation (aggregation) - lists all technologies across stack
  4. Auth data flow (relational) - traces JWT → API Gateway → Auth Service → PostgreSQL
  5. Deployment timeline (timeline) - chronological synthesis of deployment evolution
- Integrated into chat endpoints with structured fallback when LLM unavailable

---

### Phase 9 - Persistent Personal Memory *(Planned)*
**Status: Planned**

- Memory extraction from conversations and documents
- Durable fact/preference storage with workspace isolation
- Memory recall during retrieval (working memory + long-term memory)
- Memory-driven proactive suggestions and context injection

---

## Dual Mode Architecture

The system runs in two modes controlled by a single environment variable:

```
APP_MODE=mock    # default - no DB, Redis, or Ollama needed
APP_MODE=real    # PostgreSQL required; Ollama remains optional
```

Every route tries the real DB path first. If the DB is unavailable it falls back to in-memory mock data automatically - the app never hard-crashes. Switch modes by editing `.env` and restarting the backend.

| Feature | Mock mode | Real mode |
|---------|-----------|-----------|
| Auth | Dev bypass (no login needed) | JWT + HttpOnly cookies |
| Database | In-memory store | PostgreSQL 16 + pgvector |
| Document processing | Instant mock indexing | Full parse → chunk → store; optional embeddings |
| Vector search | Canned results | Native keyword + graph; optional HNSW vector fusion |
| AI chat | Fallback message | Native grounded synthesis; optional Ollama for complex questions |
| Knowledge graph | Pre-seeded demo graph | Extracted from real document chunks |
| File storage | No files saved | Local disk under `./storage` |

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL, Redis, and Ollama are optional (mock mode works without them)

### Run in Development (No Infrastructure Needed)

```bash
git clone https://github.com/sc8134/NexusAI.git
cd NexusAI/nexus-ai

# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux
pip install -r requirements.txt
uvicorn main:app --port 8001 --reload

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** - no database, no Ollama, no configuration needed.

### Optional Ollama Enhancement

```bash
# Install and start Ollama only if you want its optional model features
ollama pull qwen3:8b
ollama serve
```

Nexus chat and native retrieval work without this step. For optional vector embeddings, set `OLLAMA_EMBEDDINGS_ENABLED=true` in `backend/.env` and pull `nomic-embed-text`. Complex questions can use the Ollama chat model when it is available; otherwise Nexus answers from retrieved documents and graph evidence.

### Run with Full Infrastructure (Docker)

```bash
cp backend/.env.example backend/.env
# Edit .env: set APP_MODE=real, USE_MOCK=false, and your DB/Redis URLs
docker-compose up -d
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |
| Ollama | http://localhost:11434 |

---

## Project Structure

```
nexus-ai/
├── backend/
│   ├── ai/                    # Ollama LLM provider, RAG context retrieval
│   ├── api/routes/            # FastAPI route handlers (auth, workspaces,
│   │                          #   documents, search, chat, repositories,
│   │                          #   desktop, knowledge_graph)
│   ├── core/                  # Config, database, security, logging, mode
│   ├── mock/                  # In-memory dev store (no DB needed)
│   ├── models/                # SQLAlchemy ORM models (user, workspace,
│   │                          #   document, chunk, conversation, repository,
│   │                          #   desktop, knowledge_graph)
│   ├── services/              # document_parser, chunker, embeddings,
│   │                          #   vector_search, document_processor,
│   │                          #   file_storage, repository_analyzer,
│   │                          #   repository_parser, knowledge_graph,
│   │                          #   desktop_sync, unified_retrieval,
│   │                          #   cross_doc_synthesis
│   ├── workers/               # ARQ background job workers
│   ├── alembic/               # 6 database migrations (001-006)
│   ├── tests/                 # 100 unit tests
│   └── main.py                # FastAPI application entry point
├── frontend/
│   └── src/
│       ├── components/        # UI components (chat, search, error boundary)
│       ├── hooks/             # React hooks
│       ├── layouts/           # App layout with live status sidebar
│       ├── pages/             # Dashboard, Workspace, Repositories,
│       │                      #   KnowledgeGraph, Desktop, Settings
│       ├── services/          # Axios API client with all endpoints
│       └── types/             # TypeScript interfaces
├── docker-compose.yml
└── README.md
```

---

## API Reference

### Authentication
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/auth/register` | Register new user |
| `POST` | `/api/v1/auth/login` | Login |
| `POST` | `/api/v1/auth/refresh` | Refresh access token |
| `POST` | `/api/v1/auth/logout` | Logout |
| `GET` | `/api/v1/auth/me` | Get current user |

### Workspaces
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/workspaces` | List workspaces |
| `POST` | `/api/v1/workspaces` | Create workspace |
| `GET` | `/api/v1/workspaces/{id}` | Get workspace |
| `PATCH` | `/api/v1/workspaces/{id}` | Update workspace |
| `DELETE` | `/api/v1/workspaces/{id}` | Delete workspace |
| `GET` | `/api/v1/workspaces/{id}/stats` | Document and chunk counts |

### Documents
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/documents/upload` | Upload and auto-process document |
| `GET` | `/api/v1/documents` | List documents |
| `GET` | `/api/v1/documents/{id}` | Get document |
| `GET` | `/api/v1/documents/{id}/status` | Processing status |
| `POST` | `/api/v1/documents/{id}/process` | Manually trigger processing |
| `DELETE` | `/api/v1/documents/{id}` | Delete document and file |

### Search
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/search` | Semantic, keyword, or hybrid search |
| `GET` | `/api/v1/search/stats` | Index statistics |

### Chat
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/chat` | Send message, get native grounded response or optional Ollama synthesis |
| `POST` | `/api/v1/chat/stream` | Streaming SSE response with native fallback |
| `GET` | `/api/v1/chat/conversations` | List conversations |
| `POST` | `/api/v1/chat/conversations` | Create conversation |
| `GET` | `/api/v1/chat/conversations/{id}` | Get conversation with messages |
| `DELETE` | `/api/v1/chat/conversations/{id}` | Delete conversation |
| `GET` | `/api/v1/chat/models` | List available Ollama models |
| `GET` | `/api/v1/chat/health` | Native engine health and optional LLM status |

### Repositories
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/repositories` | List repositories |
| `POST` | `/api/v1/repositories` | Register local repository |
| `POST` | `/api/v1/repositories/clone` | Clone from remote URL |
| `GET` | `/api/v1/repositories/{id}` | Get repository |
| `DELETE` | `/api/v1/repositories/{id}` | Delete repository |
| `POST` | `/api/v1/repositories/{id}/analyze` | Run full analysis |
| `GET` | `/api/v1/repositories/{id}/tree` | File tree (depth 3) |
| `GET` | `/api/v1/repositories/{id}/stats` | Language statistics |
| `GET` | `/api/v1/repositories/{id}/commits` | Recent git commits |
| `GET` | `/api/v1/repositories/{id}/search` | Full-text code search |
| `POST` | `/api/v1/repositories/{id}/docs` | Generate repository summary |

### Knowledge Graph
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/knowledge-graph/{workspace_id}/build` | Extract entities and build graph |
| `GET` | `/api/v1/knowledge-graph/{workspace_id}/graph` | Get nodes and edges |
| `GET` | `/api/v1/knowledge-graph/{workspace_id}/entities` | List entities (filterable by type) |
| `DELETE` | `/api/v1/knowledge-graph/{workspace_id}` | Clear graph for workspace |

### System
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/health` | Backend health and service status |
| `GET` | `/api/v1/stats` | Global counts (workspaces, docs, chunks, repos, conversations) |

---

## Testing

```bash
cd backend

# Run all tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=. --cov-report=term-missing

# Skip integration tests (require live PostgreSQL)
python -m pytest tests/ -v -m "not integration"
```

Current result: **168 tests passing, 28 skipped (integration - require live DB), 0 failed**

Test coverage includes:
- Document parser (PDF, DOCX, TXT, Markdown, CSV, XLSX)
- Text chunker (all 4 strategies)
- Document processing pipeline
- Repository parser (Python and TypeScript AST)
- Chat context building and LLM configuration
- Knowledge graph entity extraction and relationship building (hybrid rule-based + LLM)
- **Unified retrieval (vector + graph multi-hop)**
- **Cross-document synthesis (structured + LLM)**
- Vector search configuration and scoring
- Search API routes

---

## Security

- Passwords hashed with bcrypt
- JWT tokens: 30-minute access, 7-day refresh
- HttpOnly, Secure, SameSite=Lax cookies
- Rate limiting on authentication endpoints
- Input validation via Pydantic v2
- SQL injection prevention via SQLAlchemy ORM
- File type validation and 50 MB size limit
- SHA-256 file deduplication

---

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and edit as needed.

```env
# Mode - mock (no DB) or real (PostgreSQL)
APP_MODE=mock
USE_MOCK=true

# Security
SECRET_KEY=your-secret-key-min-32-chars

# Database (required for real mode)
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/nexus_ai

# Redis (required for real mode background jobs)
REDIS_URL=redis://localhost:6379/0

# AI
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_EMBEDDINGS_ENABLED=false  # Set true to enable optional Ollama vectors
OLLAMA_GRAPH_EXTRACTION_ENABLED=false  # Set true for the optional Ollama graph overlay

# Storage
STORAGE_LOCAL_PATH=./storage
```

---

## License

All rights reserved. This project and its source code are proprietary and confidential. No part of this codebase may be copied, distributed, or used without explicit written permission from the author.

---

<div align="center">
Built to demonstrate production-grade full-stack engineering and local AI systems design.

NexusAI turns scattered knowledge into personal intelligence.
</div>
