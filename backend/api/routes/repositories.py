"""
Repository API routes — filesystem-based, no DB required.

Uses an in-memory store that is pre-seeded with one demo entry pointing at
the NexusAI repo itself so the UI always has something to show.

Response objects include the full field set expected by RepositoriesPage.tsx
(status, repository_type, file_count, total_lines, updated_at, etc.) so the
UI renders without TypeError.
"""
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query

from services.repository_analyzer import (
    analyze_repository,
    get_file_tree,
    get_language_stats,
    get_recent_commits,
    generate_summary,
    search_code,
)

router = APIRouter()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_NOW = "2025-01-01T00:00:00Z"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_repo(
    repo_id: str,
    name: str,
    path: str = "",
    url: str = "",
    description: str = "",
    workspace_id: str = "",
    repository_type: str = "local",
    status: str = "pending",
    created_at: str | None = None,
) -> dict:
    """Return a repository dict with all fields expected by the frontend."""
    ts = created_at or _now_iso()
    return {
        "id": repo_id,
        "name": name,
        "path": path,
        "local_path": path,
        "url": url,
        "source_url": url,
        "description": description,
        "workspace_id": workspace_id,
        "repository_type": repository_type,
        "default_branch": "main",
        "commit_hash": None,
        "status": status,
        "error_message": None,
        "metadata": {},
        "language_stats": {},
        "file_count": 0,
        "total_lines": 0,
        "analyzed": False,
        "analysis": None,
        "created_at": ts,
        "updated_at": ts,
        "indexed_at": None,
    }


# ---------------------------------------------------------------------------
# In-memory store
# ---------------------------------------------------------------------------

repositories_store: dict[str, dict] = {
    "demo-repo-1": _make_repo(
        repo_id="demo-repo-1",
        name="NexusAI",
        path="c:/Users/sc813/OneDrive/Desktop/Projects/Nexus/nexus-ai",
        url="https://github.com/sc8134/NexusAI",
        description="NexusAI backend repository",
        workspace_id="demo-workspace-1",
        repository_type="github",
        created_at=_NOW,
    )
}


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Repository not found")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("", status_code=201)
async def create_repository(data: dict):
    """Register a local path or URL."""
    repo_id = str(uuid4())
    repo = _make_repo(
        repo_id=repo_id,
        name=data.get("name", "Unnamed"),
        path=data.get("path", data.get("local_path", "")),
        url=data.get("url", data.get("source_url", "")),
        description=data.get("description", ""),
        workspace_id=data.get("workspace_id", ""),
        repository_type=data.get("repository_type", "local"),
    )
    repositories_store[repo_id] = repo
    return repo


@router.post("/clone", status_code=201)
async def clone_repository(data: dict):
    """Accept a clone request and create a repository entry with status 'cloning'."""
    repo_id = str(uuid4())
    source_url: str = data.get("source_url", data.get("url", ""))
    repo_name = source_url.rstrip("/").split("/")[-1].replace(".git", "") or "cloned-repo"
    repo = _make_repo(
        repo_id=repo_id,
        name=repo_name,
        path="",
        url=source_url,
        description=f"Cloned from {source_url}",
        workspace_id=data.get("workspace_id", ""),
        repository_type="github",
        status="cloning",
    )
    repo["default_branch"] = data.get("branch", "main")
    repositories_store[repo_id] = repo
    return repo


@router.get("")
async def list_repositories():
    """List all repositories."""
    return {"repositories": list(repositories_store.values()), "total": len(repositories_store)}


@router.get("/{repo_id}")
async def get_repository(repo_id: str):
    """Get a single repository."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return repo


@router.delete("/{repo_id}", status_code=204)
async def delete_repository(repo_id: str):
    """Remove a repository from the store."""
    if repo_id not in repositories_store:
        raise _not_found()
    del repositories_store[repo_id]


@router.post("/{repo_id}/analyze")
async def analyze_repo(repo_id: str):
    """Run filesystem analysis and store the result."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    result = analyze_repository(repo["path"], repo.get("workspace_id"))
    repositories_store[repo_id]["analysis"] = result
    repositories_store[repo_id]["analyzed"] = True
    repositories_store[repo_id]["status"] = "indexed"
    repositories_store[repo_id]["file_count"] = result.get("file_count", 0)
    repositories_store[repo_id]["total_lines"] = result.get("line_count", 0)
    repositories_store[repo_id]["language_stats"] = result.get("languages", {})
    repositories_store[repo_id]["updated_at"] = _now_iso()
    return result


@router.get("/{repo_id}/tree")
async def get_tree(repo_id: str):
    """Return the file tree (max depth 3)."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return {"tree": get_file_tree(repo["path"])}


@router.get("/{repo_id}/stats")
async def get_stats(repo_id: str):
    """Return language statistics."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return {"stats": get_language_stats(repo["path"])}


@router.get("/{repo_id}/commits")
async def get_commits(repo_id: str):
    """Return recent git commits."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return {"commits": get_recent_commits(repo["path"])}


@router.get("/{repo_id}/search")
async def search(repo_id: str, q: str = Query(..., description="Search query")):
    """Full-text search across repository source files."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    return {"results": search_code(repo["path"], q)}


@router.post("/{repo_id}/docs")
async def generate_docs(repo_id: str):
    """Generate a plain-text summary for the repository."""
    repo = repositories_store.get(repo_id)
    if repo is None:
        raise _not_found()
    summary = generate_summary(repo["path"])
    return {"summary": summary}
