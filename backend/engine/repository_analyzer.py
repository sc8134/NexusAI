"""
Repository analyzer for code intelligence.

Provides two layers:
1. Standalone filesystem functions (no DB) used by the mock-store API routes.
2. RepositoryAnalyzer class (async, DB-backed) for the full pipeline when
   real infrastructure is available.
"""
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".java": "Java",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".c": "C",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".md": "Markdown",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".html": "HTML",
    ".css": "CSS",
    ".sh": "Shell",
}

KEY_FILE_NAMES = [
    "README.md",
    "README.rst",
    "README.txt",
    "package.json",
    "requirements.txt",
    "setup.py",
    "setup.cfg",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    ".gitignore",
    "Dockerfile",
    "docker-compose.yml",
    "Makefile",
]

# ---------------------------------------------------------------------------
# Standalone filesystem functions
# ---------------------------------------------------------------------------


def get_language_stats(repo_path: str) -> dict:
    """
    Walk the repo and return per-language file/line counts and percentages.

    Returns:
        {language_name: {file_count: int, line_count: int, percentage: float}}
    """
    root = Path(repo_path)
    stats: dict[str, dict] = {}

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune skipped dirs in-place so os.walk won't descend into them
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for filename in filenames:
            ext = Path(filename).suffix.lower()
            lang = EXTENSION_TO_LANGUAGE.get(ext)
            if lang is None:
                continue
            filepath = Path(dirpath) / filename
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
                    line_count = sum(1 for _ in fh)
            except OSError:
                line_count = 0
            if lang not in stats:
                stats[lang] = {"file_count": 0, "line_count": 0}
            stats[lang]["file_count"] += 1
            stats[lang]["line_count"] += line_count

    total_lines = sum(v["line_count"] for v in stats.values())
    for lang_stats in stats.values():
        lang_stats["percentage"] = (
            round(lang_stats["line_count"] / total_lines * 100, 2)
            if total_lines > 0
            else 0.0
        )
    return stats


def get_file_tree(repo_path: str, max_depth: int = 3) -> list:
    """
    Return a nested list of dicts representing the file tree.

    Each entry: {name, path, type: 'file'|'dir', children, size, extension}
    """
    root = Path(repo_path)

    def _build(directory: Path, current_depth: int) -> list:
        entries = []
        try:
            items = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except PermissionError:
            return entries

        for item in items:
            if item.name in SKIP_DIRS:
                continue
            rel = str(item.relative_to(root)).replace("\\", "/")
            if item.is_dir():
                children = _build(item, current_depth + 1) if current_depth < max_depth else []
                entries.append(
                    {
                        "name": item.name,
                        "path": rel,
                        "type": "dir",
                        "children": children,
                        "size": 0,
                        "extension": "",
                    }
                )
            else:
                try:
                    size = item.stat().st_size
                except OSError:
                    size = 0
                entries.append(
                    {
                        "name": item.name,
                        "path": rel,
                        "type": "file",
                        "children": [],
                        "size": size,
                        "extension": item.suffix.lower(),
                    }
                )
        return entries

    return _build(root, 1)


def extract_key_files(repo_path: str) -> dict:
    """
    Look for well-known config/meta files and return their info and preview.

    Returns:
        {filename: {path, exists, size, preview}}
    """
    root = Path(repo_path)
    result: dict[str, dict] = {}

    for name in KEY_FILE_NAMES:
        candidate = root / name
        if candidate.exists() and candidate.is_file():
            try:
                size = candidate.stat().st_size
                with open(candidate, "r", encoding="utf-8", errors="replace") as fh:
                    preview = fh.read(500)
            except OSError:
                size = 0
                preview = ""
            result[name] = {
                "path": str(candidate).replace("\\", "/"),
                "exists": True,
                "size": size,
                "preview": preview,
            }
        else:
            result[name] = {"path": "", "exists": False, "size": 0, "preview": ""}

    return result


def get_recent_commits(repo_path: str, limit: int = 10) -> list:
    """
    Return the last *limit* git commits as a list of dicts.

    Each entry: {hash, message, author, date}
    Returns [] if the directory is not a git repo or git is unavailable.
    """
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                repo_path,
                "log",
                "--oneline",
                f"-n{limit}",
                "--format=%H|%s|%an|%ai",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return []
        commits = []
        for line in result.stdout.strip().splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append(
                    {
                        "hash": parts[0],
                        "message": parts[1],
                        "author": parts[2],
                        "date": parts[3],
                    }
                )
        return commits
    except Exception:
        return []


def generate_summary(repo_path: str, llm_service=None) -> str:
    """
    Return a 2-3 sentence summary of the repository.

    Uses llm_service if provided; falls back to a static description derived
    from the language stats and key files.  Never raises.
    """
    try:
        lang_stats = get_language_stats(repo_path)
        key_files = extract_key_files(repo_path)

        # Try LLM path
        if llm_service is not None:
            try:
                top_langs = sorted(lang_stats.items(), key=lambda x: -x[1]["line_count"])[:3]
                lang_summary = ", ".join(f"{l} ({v['line_count']} lines)" for l, v in top_langs)
                known = [n for n, info in key_files.items() if info["exists"]]
                prompt = (
                    f"Summarize this code repository in 2-3 sentences. "
                    f"Languages: {lang_summary}. "
                    f"Key files: {', '.join(known[:5])}."
                )
                return str(llm_service.generate(prompt))
            except Exception:
                pass  # fall through to static summary

        # Static fallback
        repo_name = Path(repo_path).name
        total_files = sum(v["file_count"] for v in lang_stats.values())
        total_lines = sum(v["line_count"] for v in lang_stats.values())

        if not lang_stats:
            return f"{repo_name} is a code repository with {total_files} files."

        top_langs = sorted(lang_stats.items(), key=lambda x: -x[1]["line_count"])[:3]
        lang_str = ", ".join(f"{l} ({v['percentage']}%)" for l, v in top_langs)
        readme = key_files.get("README.md", {})

        summary_parts = [
            f"{repo_name} contains {total_files} files and {total_lines:,} lines of code.",
            f"Primary languages: {lang_str}.",
        ]
        if readme.get("exists") and readme.get("preview"):
            first_line = readme["preview"].splitlines()[0].lstrip("# ").strip()
            if first_line:
                summary_parts.append(first_line)

        return " ".join(summary_parts)
    except Exception:
        return f"Repository at {repo_path}."


def search_code(repo_path: str, query: str, max_results: int = 20) -> list:
    """
    Case-insensitive text search across all non-binary files.

    Returns list of {file_path, line_number, line_content, context}.
    context contains up to 1 line before and after the match, joined with '\\n'.
    """
    root = Path(repo_path)
    results: list[dict] = []
    query_lower = query.lower()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for filename in filenames:
            filepath = Path(dirpath) / filename
            # Skip binary-ish files by extension heuristic
            if filepath.suffix.lower() in {
                ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin",
                ".jpg", ".jpeg", ".png", ".gif", ".webp", ".ico",
                ".pdf", ".zip", ".gz", ".tar", ".whl", ".lock",
            }:
                continue
            try:
                with open(filepath, "r", encoding="utf-8", errors="strict") as fh:
                    lines = fh.readlines()
            except (OSError, UnicodeDecodeError):
                continue

            rel_path = str(filepath.relative_to(root)).replace("\\", "/")
            for idx, line in enumerate(lines):
                if query_lower in line.lower():
                    before = lines[idx - 1].rstrip("\n") if idx > 0 else ""
                    after = lines[idx + 1].rstrip("\n") if idx < len(lines) - 1 else ""
                    context_parts = [p for p in [before, after] if p]
                    results.append(
                        {
                            "file_path": rel_path,
                            "line_number": idx + 1,
                            "line_content": line.rstrip("\n"),
                            "context": "\n".join(context_parts),
                        }
                    )
                    if len(results) >= max_results:
                        return results
    return results


def analyze_repository(repo_path: str, workspace_id: str = None) -> dict:
    """
    Full repository analysis (filesystem-only, no DB required).

    Returns a dict with:
        repo_path, workspace_id, languages, file_count, line_count,
        file_tree, key_files, recent_commits, analyzed_at
    """
    languages = get_language_stats(repo_path)
    file_count = sum(v["file_count"] for v in languages.values())
    line_count = sum(v["line_count"] for v in languages.values())
    file_tree = get_file_tree(repo_path, max_depth=3)
    key_files = extract_key_files(repo_path)
    recent_commits = get_recent_commits(repo_path)
    analyzed_at = datetime.now(timezone.utc).isoformat()

    return {
        "repo_path": repo_path,
        "workspace_id": workspace_id,
        "languages": languages,
        "file_count": file_count,
        "line_count": line_count,
        "file_tree": file_tree,
        "key_files": key_files,
        "recent_commits": recent_commits,
        "analyzed_at": analyzed_at,
    }


# ---------------------------------------------------------------------------
# DB-backed RepositoryAnalyzer class (requires real DB / models)
# Kept here for forward-compatibility but not imported by the mock routes.
# ---------------------------------------------------------------------------

def get_repository_analyzer():
    """
    Return an instance of RepositoryAnalyzer.

    If the DB models or services are unavailable (e.g. during unit tests or
    mock mode) this returns None.  Callers must handle None gracefully.
    """
    try:
        from services._repository_analyzer_full import RepositoryAnalyzer
        return RepositoryAnalyzer()
    except Exception:
        return None

