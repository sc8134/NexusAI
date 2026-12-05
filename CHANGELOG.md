# NexusAI Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Initial desktop companion package (`services/desktop/nexus_desktop/`)
- Local HTTP agent on `127.0.0.1:47821`
- Protocol handler registration (`nexus://`)
- System tray integration with status display
- Native window (WebView) via pywebview
- Clipboard monitoring for link detection
- Watch folder monitoring for `.txt`, `.url`, `.webloc` files
- Browser cookie extraction (Firefox, Chrome, Edge, Brave)
- Activity log with JSONL storage
- Outbox for offline usage reporting
- Pairing with main NexusAI server
- Cross-platform build scripts (Windows, macOS, Linux)
- GitHub Actions release workflow

### Changed
- Removed all em dashes from codebase
- Improved code quality across frontend and backend

## [0.1.0] - 2026-12-05

### Added
- Phase 1: Foundation (JWT auth, workspaces, file upload)
- Phase 2: Knowledge Engine (document parsing, chunking, embeddings, vector search)
- Phase 3: AI Workspace (Ollama LLM, RAG, streaming chat)
- Phase 4: Repository Intelligence (Git analysis, code search, AST symbols)
- Phase 5: Desktop Companion (folder sync, file watchers, desktop client)
- Phase 6: Knowledge Graph (entity extraction, D3 visualization)

### Infrastructure
- Dual-mode architecture (mock/real)
- Docker Compose for local development
- Render/Fly.io deployment configs
- Comprehensive test suite (100 tests passing)

---

## Release Notes Template

### Version X.Y.Z - YYYY-MM-DD

#### Added
- 

#### Changed
- 

#### Fixed
- 

#### Security
- 

#### Deprecated
- 

#### Removed
- 