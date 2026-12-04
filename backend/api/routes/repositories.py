"""
Repository API routes — filesystem-based, no DB required.

Uses an in-memory store that is pre-seeded with one demo entry pointing at
the NexusAI repo itself so the UI always has something to show.
"""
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
# In-memory store
# ---------------------------------------------------------------------------

repositories_store: dict[str, dict] = {
    "demo-repo-1": {
        "id": "demo-repo-1",
        "name": "NexusAI",
        "path": "c:/Users/sc813/OneDrive/Desktop/Projects/Nexus/nexus-ai",
        "url": "https://github.com/sc8134/NexusAI",
        "description": "NexusAI backend repository",
        "workspace_id": "demo-workspace-1",
        "analyzed": False,
        "analysis": None,
        "created_at": "2025-01-01T00:00:00Z",
    }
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
    from datetime import datetime, timezone

    repo = {
        "id": repo_id,
        "name": data.get("name", "Unnamed"),
        "path": data.get("path", data.get("local_path", "")),
        "url": data.get("url", data.get("source_url", "")),
        "description": data.get("description", ""),
        "workspace_id": data.get("workspace_id", ""),
        "analyzed": False,
        "analysis": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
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
