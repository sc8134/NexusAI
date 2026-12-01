# NexusAI

> **Personal Intelligence Operating System**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![pgvector](https://img.shields.io/badge/pgvector-0.5-336791?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Ollama](https://img.shields.io/badge/Ollama-Local_AI-black?logo=ollama&logoColor=white)](https://ollama.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## What is NexusAI?

NexusAI is not a chatbot. It is a **Personal Intelligence Operating System** — a fully local, privacy-first platform that transforms your documents, notes, projects, and knowledge into an intelligent, searchable, AI-powered workspace.

Instead of asking a generic AI questions, you interact with **your own information**:

- Upload documents (PDF, DOCX, TXT, Markdown, CSV, XLSX)
- Search them semantically — find meaning, not just keywords
- Chat with your documents using local AI models
- Organize everything into isolated workspaces
- Keep all data on your machine — no cloud, no external APIs required

---

## Core Philosophy

| Principle | Description |
|-----------|-------------|
| 🏠 **Local First** | Runs entirely on your hardware via Ollama |
| 🔒 **Privacy First** | No data leaves your machine |
| 💰 **Cost Free** | No OpenAI, Gemini, or Anthropic keys required |
| 🧠 **Intelligence First** | Built to understand, not just store |
| ⚡ **Production Grade** | Clean architecture, tested, maintainable |

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Radix UI, TanStack Query, Zustand |
| **Backend** | FastAPI, Python 3.11+, SQLAlchemy 2.0, Alembic, Pydantic v2 |
| **Database** | PostgreSQL 16 + pgvector (HNSW index for ANN search) |
| **Cache / Queue** | Redis 7 + ARQ (async background workers) |
| **AI / Embeddings** | Ollama — `nomic-embed-text` (768-dim), `qwen3:8b`, `llama3`, `deepseek`, `phi` |
| **Search** | Hybrid search — semantic (cosine similarity) + keyword (pg_trgm) + RRF fusion |
| **Infrastructure** | Docker, Docker Compose |

---

## Build Roadmap

### ✅ Phase 1 — Foundation
> **Status: Complete**

- JWT authentication with HttpOnly cookies, bcrypt password hashing, rate limiting
- Multi-tenant workspace management with role-based access control (owner / admin / member / viewer)
- File upload with SHA-256 deduplication and local storage
- PostgreSQL schema, Alembic migrations, async SQLAlchemy 2.0

---

### ✅ Phase 2 — Knowledge Engine
> **Status: Complete**

- Document parsing — PDF, DOCX, TXT, Markdown, CSV, XLSX
- Intelligent text chunking — recursive (structure-aware), fixed-size, markdown-header, sentence-boundary strategies
- Token counting via `tiktoken` (cl100k_base encoding)
- Embedding generation — Ollama `nomic-embed-text` (768-dim), batched, retried
- pgvector storage with HNSW index for approximate nearest-neighbour search
- Semantic search (cosine distance), keyword search (pg_trgm), hybrid search (Reciprocal Rank Fusion)
- Background document processing pipeline — ARQ + Redis, job tracking, progress callbacks, exponential backoff retry
- 69 unit tests passing

---

### ✅ Phase 3 — AI Workspace
> **Status: Complete**

- Ollama LLM integration — `qwen3:8b` default, supports `llama3`, `deepseek-r1`, `phi3`, `mistral`
- RAG pipeline — retrieve relevant document chunks → build context → generate response
- Streaming chat responses via Server-Sent Events (SSE)
- Conversation history with persistent message storage
- Context-aware responses citing source documents and chunk numbers
- Graceful degradation — works without Ollama in development mode
- `/chat`, `/chat/stream`, `/chat/conversations`, `/chat/models`, `/chat/health` endpoints

---

### 🔲 Phase 4 — Repository Intelligence
> **Status: Planned**

- Git repository analysis and understanding
- Automatic documentation generation
- Code explanation and architecture discovery
- Dependency mapping across languages (Python, TypeScript, JavaScript)

---

### 🔲 Phase 5 — Desktop Companion
> **Status: Planned**

- Local folder monitoring and background indexing
- File system sync with the NexusAI workspace
- Offline-capable desktop agent
- Native system tray integration

---

### 🔲 Phase 6 — Knowledge Graph
> **Status: Planned**

- Entity extraction and linking across documents
- Relationship discovery between concepts, people, projects
- Interactive visual knowledge graph exploration
- Cross-workspace intelligence

---

## Development Mode

> **No database, Redis, or Ollama installation required to run in development.**

The app runs on in-memory mock data during development. All infrastructure is wired in the final phase.

| Feature | Development | Production |
|---------|-------------|------------|
| Auth | Disabled (dev bypass) | JWT + HttpOnly cookies |
| Database | In-memory mock data | PostgreSQL 16 + pgvector |
| Vector Search | Mock results | HNSW semantic + hybrid search |
| Document Processing | Instant mock indexing | Full parse → chunk → embed pipeline |
| AI Chat | Mock replies | Ollama local LLM via RAG |
| Background Jobs | No-op | ARQ + Redis worker |

> To enable real AI chat: `ollama pull qwen3:8b` then restart the backend.

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- *(Optional for full features)* Docker, PostgreSQL, Redis, Ollama

### Run in Development (No Infrastructure Needed)

```bash
# Clone
git clone https://github.com/sc8134/NexusAI.git
cd NexusAI/nexus-ai

# Backend
cd backend
py -3.11 -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux
pip install -r requirements.txt
uvicorn main:app --port 8001 --reload

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**

### Run with Full Infrastructure (Docker)

```bash
cp backend/.env.example backend/.env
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
│   ├── ai/                  # LLM providers, RAG context retrieval
│   ├── api/routes/          # FastAPI route handlers
│   ├── core/                # Config, database, security, logging, exceptions
│   ├── mock/                # In-memory dev store (no DB needed)
│   ├── models/              # SQLAlchemy ORM models
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Document parser, chunker, embeddings, vector search
│   ├── workers/             # ARQ background job workers
│   ├── alembic/             # Database migrations
│   ├── tests/               # 69 unit tests
│   └── main.py              # FastAPI application entry point
├── frontend/
│   └── src/
│       ├── components/      # UI components (chat panel, search, document viewer)
│       ├── hooks/           # React hooks
│       ├── layouts/         # App layout and sidebar
│       ├── pages/           # Dashboard, Workspace, Settings
│       ├── services/        # Axios API client
│       └── types/           # TypeScript interfaces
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
| `POST` | `/api/v1/auth/refresh` | Refresh token |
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

### Documents
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/documents/upload` | Upload document |
| `GET` | `/api/v1/documents` | List documents |
| `GET` | `/api/v1/documents/{id}` | Get document |
| `GET` | `/api/v1/documents/{id}/status` | Processing status |
| `DELETE` | `/api/v1/documents/{id}` | Delete document |

### Search
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/search` | Semantic / keyword / hybrid search |
| `GET` | `/api/v1/search/stats` | Index statistics |

### Chat (Phase 3)
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/chat` | Send message, get RAG response |
| `POST` | `/api/v1/chat/stream` | Streaming SSE response |
| `GET` | `/api/v1/chat/conversations` | List conversations |
| `POST` | `/api/v1/chat/conversations` | Create conversation |
| `GET` | `/api/v1/chat/conversations/{id}` | Get conversation + messages |
| `DELETE` | `/api/v1/chat/conversations/{id}` | Delete conversation |
| `GET` | `/api/v1/chat/models` | List available Ollama models |
| `GET` | `/api/v1/chat/health` | LLM health check |

---

## Testing

```bash
cd backend

# Run all unit tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=. --cov-report=term-missing

# Skip integration tests (requires live DB)
python -m pytest tests/ -v -m "not integration"
```

**Current: 69 tests passing, 0 failures**

---

## Security

- Passwords hashed with bcrypt (cost factor 12)
- JWT tokens — access: 30 min, refresh: 7 days
- HttpOnly, Secure, SameSite=Lax cookies
- Rate limiting on authentication endpoints
- Input validation via Pydantic v2
- SQL injection prevention via SQLAlchemy ORM
- File type validation and size limits (50MB)
- SHA-256 file deduplication

---

## Environment Variables

```env
# Application
ENVIRONMENT=development
SECRET_KEY=your-secret-key-min-32-chars

# Database
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/nexus_ai

# Redis
REDIS_URL=redis://localhost:6379/0

# AI
OLLAMA_BASE_URL=http://localhost:11434

# Storage
STORAGE_LOCAL_PATH=./storage
STORAGE_MAX_FILE_SIZE=52428800
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

<div align="center">

**Built with focus on production-grade engineering, local-first AI, and clean system design.**

*NexusAI — turning scattered knowledge into personal intelligence.*

</div>
