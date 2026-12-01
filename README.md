# NexusAI

> **Personal Intelligence Operating System**

Transform files, knowledge, projects, and ideas into an intelligent, searchable, AI-powered workspace.

## Vision

NexusAI is not another AI chatbot. It's a Personal Intelligence Operating System that helps users organize, understand, search, connect, and automate their digital knowledge.

Instead of asking generic AI questions, users interact with their own information:
- Documents & Notes
- Projects & Repositories
- Research Papers & PDFs
- Tasks & Knowledge Bases

## Features

### Phase 1: Foundation ✅
- **Authentication** - JWT with HttpOnly cookies, password hashing, rate limiting *(backend complete — disabled in frontend during development)*
- **Workspaces** - Multi-tenant workspace management with role-based access
- **File Upload** - Document upload with validation, deduplication, local storage
- **PostgreSQL + pgvector** - Vector database for semantic search

### Phase 2: Knowledge Engine (Planned)
- Document parsing (PDF, DOCX, TXT, MD, CSV, XLSX)
- Text chunking and embedding generation
- pgvector similarity search
- Hybrid ranking (semantic + keyword)

### Phase 3: AI Workspace (Planned)
- Chat with documents
- Context retrieval and ranking
- Local LLM integration (Ollama)
- Conversation history

### Phase 4: Repository Intelligence (Planned)
- Git repository analysis
- Code understanding
- Auto-documentation generation

### Phase 5: Desktop Companion (Planned)
- Local folder monitoring
- Background indexing
- Offline search

### Phase 6: Knowledge Graph (Planned)
- Entity linking
- Relationship discovery
- Visual exploration

## Tech Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, Shadcn UI, TanStack Query, React Router |
| **Backend** | FastAPI, Python 3.13+, SQLAlchemy 2.0, Alembic, Pydantic |
| **Database** | PostgreSQL 16, pgvector |
| **Cache/Queue** | Redis 7 |
| **AI** | Ollama (local LLMs) |
| **Infrastructure** | Docker, Docker Compose |

## Development Mode

**No database, Redis, or Ollama required** to run in development mode. The app runs entirely on in-memory mock data — no external services needed.

All routes serve in-memory mock data by default. Database integration (PostgreSQL + pgvector) will be wired in a future phase.

### Completed Phases

| Phase | Description | Status |
|---|---|---|
| **Phase 1** | Auth (JWT + HttpOnly cookies), workspaces, multi-tenant RBAC | ✅ Architecturally complete |
| **Phase 2** | Document processing (parse → chunk → embed), vector search, pgvector | ✅ Architecturally complete |
| **Phase 3** | AI workspace, RAG chat, local LLM (Ollama), conversation history | ✅ Architecturally complete |

### Running the Backend

```bash
cd nexus-ai/backend
.venv\Scripts\python.exe -m uvicorn main:app --port 8001 --reload
```

### Enabling AI Chat

Install [Ollama](https://ollama.com) and pull the model:

```bash
ollama pull qwen3:8b
```

Once Ollama is running, the chat routes will use the local LLM instead of returning mock responses.

### Infrastructure Summary

| Feature | Dev status | Production plan |
|---|---|---|
| Authentication | Disabled — no login/register required | JWT + HttpOnly cookies (backend complete) |
| Database | Mock in-memory data | PostgreSQL 16 + pgvector |
| Vector search | Mock results | pgvector HNSW semantic + hybrid search |
| Document processing | Instant mock indexing | parse → chunk → embed pipeline (complete) |
| AI chat | Mock replies (or live with Ollama) | Ollama local LLM (complete) |
| Background jobs | No-op | ARQ + Redis worker (complete) |

> **To re-enable infrastructure:** Restore the original `core/__init__.py`, `main.py`, and route files from git history. Set up PostgreSQL + Redis, run `alembic upgrade head`, start Ollama, and the full system is ready.



### Prerequisites
- Docker & Docker Compose
- Git

### Development Setup

```bash
# Clone the repository
git clone <repository-url>
cd nexus-ai

# Copy environment files
cp backend/.env.example backend/.env

# Start all services
docker-compose up -d

# View logs
docker-compose logs -f backend
```

The application will be available at:
- **Frontend**: http://localhost:5173
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **Database**: localhost:5432
- **Redis**: localhost:6379
- **Ollama**: http://localhost:11434

### Manual Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set up environment
cp .env.example .env
# Edit .env with your settings

# Run migrations
alembic upgrade head

# Start development server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Manual Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```

## Project Structure

```
nexus-ai/
├── backend/
│   ├── api/           # API routes and dependencies
│   ├── core/          # Configuration, database, security, logging
│   ├── models/        # SQLAlchemy models
│   ├── schemas/       # Pydantic schemas
│   ├── services/      # Business logic
│   ├── workers/       # Background workers
│   ├── ai/            # AI provider integrations
│   ├── vector/        # Vector search utilities
│   ├── storage/       # File storage
│   ├── jobs/          # Job definitions
│   ├── alembic/       # Database migrations
│   ├── main.py        # FastAPI app entry point
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/  # React components
│   │   ├── pages/       # Page components
│   │   ├── hooks/       # Custom hooks
│   │   ├── layouts/     # Layout components
│   │   ├── services/    # API services
│   │   ├── store/       # State management
│   │   ├── types/       # TypeScript types
│   │   └── utils/       # Utilities
│   ├── package.json
│   └── vite.config.ts
├── infra/             # Infrastructure scripts
├── docker-compose.yml
└── README.md
```

## API Endpoints

### Authentication
- `POST /api/v1/auth/register` - Register new user
- `POST /api/v1/auth/login` - Login
- `POST /api/v1/auth/refresh` - Refresh access token
- `POST /api/v1/auth/logout` - Logout
- `GET /api/v1/auth/me` - Get current user
- `PATCH /api/v1/auth/me` - Update profile
- `POST /api/v1/auth/change-password` - Change password

### Workspaces
- `GET /api/v1/workspaces` - List workspaces
- `POST /api/v1/workspaces` - Create workspace
- `GET /api/v1/workspaces/{id}` - Get workspace
- `PATCH /api/v1/workspaces/{id}` - Update workspace
- `DELETE /api/v1/workspaces/{id}` - Delete workspace
- `GET /api/v1/workspaces/{id}/members` - List members
- `POST /api/v1/workspaces/{id}/members` - Add member
- `PATCH /api/v1/workspaces/{id}/members/{member_id}` - Update member
- `DELETE /api/v1/workspaces/{id}/members/{member_id}` - Remove member

### Documents
- `POST /api/v1/documents/upload` - Upload document
- `GET /api/v1/documents` - List documents
- `GET /api/v1/documents/{id}` - Get document
- `GET /api/v1/documents/{id}/status` - Get processing status
- `DELETE /api/v1/documents/{id}` - Delete document

## Environment Variables

### Backend (.env)
```env
# Application
ENVIRONMENT=development
DEBUG=true
SECRET_KEY=your-secret-key-min-32-chars

# Database
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/nexus_ai

# Redis
REDIS_URL=redis://localhost:6379/0

# Storage
STORAGE_LOCAL_PATH=./storage
STORAGE_MAX_FILE_SIZE=52428800

# AI (Optional)
OLLAMA_BASE_URL=http://localhost:11434
```

### Frontend (.env)
```env
VITE_API_URL=http://localhost:8000/api/v1
```

## Development

### Running Tests

```bash
# Backend tests
cd backend
pytest

# Frontend tests
cd frontend
npm test
```

### Code Quality

```bash
# Backend
cd backend
black .
isort .
ruff check .
mypy .

# Frontend
cd frontend
npm run lint
```

### Database Migrations

```bash
cd backend
# Create new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## Production Deployment

1. Set `ENVIRONMENT=production` in backend `.env`
2. Generate strong `SECRET_KEY`
3. Configure PostgreSQL with proper credentials
4. Set up Redis with authentication
5. Configure CORS origins for your domain
6. Use a reverse proxy (nginx) with SSL
7. Set up monitoring and logging

## Security

- Passwords hashed with bcrypt
- JWT tokens with short expiry (access: 30min, refresh: 7 days)
- HttpOnly, Secure, SameSite cookies
- Rate limiting on auth endpoints
- Input validation with Pydantic
- SQL injection prevention via SQLAlchemy ORM

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Roadmap

See [PROJECT_SPEC.md](PROJECT_SPEC.md) for detailed project specification and roadmap.

---

Built with ❤️ as a portfolio project demonstrating production-grade full-stack engineering and AI systems design.