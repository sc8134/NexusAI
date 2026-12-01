# NexusAI

> **Personal Intelligence Operating System**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![pgvector](https://img.shields.io/badge/pgvector-0.5-336791?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Ollama](https://img.shields.io/badge/Ollama-Local_AI-black?logo=ollama&logoColor=white)](https://ollama.com)
[![License](https://img.shields.io/badge/License-Proprietary-red.svg)](#)

---

## What is NexusAI?

NexusAI is not a chatbot. It is a Personal Intelligence Operating System, a fully local, privacy-first platform that turns your documents, notes, projects, and knowledge into an intelligent, searchable, AI-powered workspace.

Instead of asking a generic AI questions, you interact with your own information:

- Upload documents (PDF, DOCX, TXT, Markdown, CSV, XLSX)
- Search them semantically to find meaning, not just keywords
- Chat with your documents using local AI models
- Organize everything into isolated workspaces
- Keep all data on your machine with no cloud or external APIs required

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
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Radix UI, TanStack Query |
| **Backend** | FastAPI, Python 3.11+, SQLAlchemy 2.0, Alembic, Pydantic v2 |
| **Database** | PostgreSQL 16 + pgvector (HNSW index for fast similarity search) |
| **Cache / Queue** | Redis 7 + ARQ (async background workers) |
| **AI / Embeddings** | Ollama with nomic-embed-text (768-dim), qwen3:8b, llama3, deepseek, phi |
| **Search** | Hybrid search combining semantic cosine similarity, keyword pg_trgm, and RRF fusion |
| **Infrastructure** | Docker, Docker Compose |

---

## Build Roadmap

### Phase 1 - Foundation
**Status: Complete**

- JWT authentication with HttpOnly cookies, bcrypt password hashing, and rate limiting
- Multi-tenant workspace management with role-based access control (owner, admin, member, viewer)
- File upload with SHA-256 deduplication and local storage
- PostgreSQL schema with Alembic migrations and async SQLAlchemy 2.0

---

### Phase 2 - Knowledge Engine
**Status: Complete**

- Document parsing for PDF, DOCX, TXT, Markdown, CSV, and XLSX formats
- Intelligent text chunking with four strategies: recursive structure-aware, fixed-size, markdown-header, and sentence-boundary
- Token counting via tiktoken using cl100k_base encoding
- Embedding generation using Ollama nomic-embed-text at 768 dimensions, batched and retried
- pgvector storage with HNSW index for approximate nearest-neighbour search
- Semantic search, keyword search, and hybrid search with Reciprocal Rank Fusion
- Background document processing pipeline using ARQ and Redis with job tracking and exponential backoff retry
- 69 unit tests passing

---

### Phase 3 - AI Workspace
**Status: Complete**

- Ollama LLM integration with qwen3:8b as default, also supporting llama3, deepseek-r1, phi3, and mistral
- RAG pipeline that retrieves relevant document chunks, builds context, and generates grounded responses
- Streaming chat responses via Server-Sent Events
- Conversation history with persistent message storage
- Responses that cite source documents and chunk numbers
- Graceful fallback that works without Ollama running in development
- Endpoints for chat, streaming, conversations, model listing, and health checks

---

### Phase 4 - Repository Intelligence
**Status: Planned**

- Git repository analysis and code understanding
- Automatic documentation generation
- Architecture discovery and dependency mapping across Python, TypeScript, and JavaScript

---

### Phase 5 - Desktop Companion
**Status: Planned**

- Local folder monitoring and background indexing
- File system sync with the NexusAI workspace
- Offline-capable desktop agent with system tray integration

---

### Phase 6 - Knowledge Graph
**Status: Planned**

- Entity extraction and relationship discovery across documents
- Cross-workspace intelligence
- Interactive visual knowledge graph exploration

---

## Development Mode

No database, Redis, or Ollama installation is required to run in development. The app runs on in-memory mock data so you can build and test the UI without setting up any infrastructure.

| Feature | Development | Production |
|---------|-------------|------------|
| Auth | Disabled (dev bypass) | JWT + HttpOnly cookies |
| Database | In-memory mock data | PostgreSQL 16 + pgvector |
| Vector Search | Mock results | HNSW semantic + hybrid search |
| Document Processing | Instant mock indexing | Full parse, chunk, embed pipeline |
| AI Chat | Mock replies | Ollama local LLM via RAG |
| Background Jobs | No-op | ARQ + Redis worker |

To enable real AI chat, run `ollama pull qwen3:8b` and restart the backend.

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker, PostgreSQL, Redis, and Ollama are optional for full features

### Run in Development (No Infrastructure Needed)

```bash
# Clone
git clone https://github.com/sc8134/NexusAI.git
cd NexusAI/nexus-ai

# Backend
cd backend
py -3.11 -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux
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
│   ├── ai/                  # LLM providers and RAG context retrieval
│   ├── api/routes/          # FastAPI route handlers
│   ├── core/                # Config, database, security, logging, exceptions
│   ├── mock/                # In-memory dev store (no DB needed)
│   ├── models/              # SQLAlchemy ORM models
│   ├── schemas/             # Pydantic request and response schemas
│   ├── services/            # Document parser, chunker, embeddings, vector search
│   ├── workers/             # ARQ background job workers
│   ├── alembic/             # Database migrations
│   ├── tests/               # 69 unit tests
│   └── main.py              # FastAPI application entry point
├── frontend/
│   └── src/
│       ├── components/      # UI components including chat panel, search, document viewer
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
| `POST` | `/api/v1/search` | Semantic, keyword, or hybrid search |
| `GET` | `/api/v1/search/stats` | Index statistics |

### Chat
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/chat` | Send message, get RAG response |
| `POST` | `/api/v1/chat/stream` | Streaming SSE response |
| `GET` | `/api/v1/chat/conversations` | List conversations |
| `POST` | `/api/v1/chat/conversations` | Create conversation |
| `GET` | `/api/v1/chat/conversations/{id}` | Get conversation with messages |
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

# Skip integration tests (require a live database)
python -m pytest tests/ -v -m "not integration"
```

Current result: **69 tests passing, 0 failures**

---

## Security

- Passwords hashed with bcrypt
- JWT tokens with 30-minute access and 7-day refresh expiry
- HttpOnly, Secure, SameSite=Lax cookies
- Rate limiting on authentication endpoints
- Input validation via Pydantic v2
- SQL injection prevention via SQLAlchemy ORM
- File type validation and 50MB size limit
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

All rights reserved. This project and its source code are proprietary and confidential. No part of this codebase may be copied, distributed, or used without explicit written permission from the author.

---

<div align="center">

Built to demonstrate production-grade full-stack engineering and local AI systems design.

*NexusAI turns scattered knowledge into personal intelligence.*

</div>
