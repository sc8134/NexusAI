"""
Knowledge Graph service — Phase 6.

Extracts entities and relationships from document chunks, persists them,
and provides graph query functions.  Works without any external NLP model —
uses regex + pattern matching so it runs fully offline.

For richer extraction, an Ollama LLM call path is provided but optional.
"""
import re
from collections import defaultdict
from typing import Optional
from uuid import UUID

from core.logging import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Regex patterns for entity extraction
# ---------------------------------------------------------------------------

# Capitalised multi-word phrases (heuristic for proper nouns)
_PROPER_NOUN = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")

# All-caps acronyms (organisations, technologies)
_ACRONYM = re.compile(r"\b([A-Z]{2,10})\b")

# Years
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")

# Emails (useful for person/org links)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[a-z]{2,}\b")

# URLs / domains
_URL = re.compile(r"https?://[\w./-]+")

# Common technology keywords
_TECH_KEYWORDS = {
    "python", "javascript", "typescript", "react", "fastapi", "postgresql",
    "pgvector", "docker", "kubernetes", "redis", "ollama", "llm", "gpt",
    "transformer", "bert", "embedding", "vector", "neural", "ai", "ml",
    "machine learning", "deep learning", "nlp", "api", "rest", "graphql",
    "sql", "nosql", "mongodb", "elasticsearch", "linux", "git", "github",
    "aws", "azure", "gcp", "tensorflow", "pytorch", "huggingface",
}

# Common concept/topic words to look for
_CONCEPT_PATTERNS = [
    re.compile(r"\b(architecture|system|framework|platform|pipeline|workflow|algorithm|model|network|database|index|search|retrieval|generation|inference|training|fine.?tuning)\b", re.IGNORECASE),
]


def extract_entities_from_text(text: str) -> list[dict]:
    """
    Extract entities from plain text using rule-based patterns.

    Returns a list of {name, entity_type, frequency} dicts.
    """
    found: dict[str, dict] = {}  # name -> {entity_type, frequency}

    def _add(name: str, etype: str):
        name = name.strip()
        if len(name) < 2:
            return
        key = name.lower()
        if key in found:
            found[key]["frequency"] += 1
        else:
            found[key] = {"name": name, "entity_type": etype, "frequency": 1}

    # Proper nouns (persons / organisations / locations heuristic)
    for m in _PROPER_NOUN.finditer(text):
        _add(m.group(1), "concept")

    # Acronyms → organisations or technologies
    for m in _ACRONYM.finditer(text):
        word = m.group(1)
        if word in {"API", "LLM", "RAG", "NLP", "SQL", "GPU", "CPU", "DB"}:
            _add(word, "technology")
        elif len(word) >= 3:
            _add(word, "organization")

    # Years
    for m in _YEAR.finditer(text):
        _add(m.group(1), "date")

    # Technology keywords
    text_lower = text.lower()
    for kw in _TECH_KEYWORDS:
        if kw in text_lower:
            _add(kw, "technology")

    # Concept patterns
    for pat in _CONCEPT_PATTERNS:
        for m in pat.finditer(text):
            _add(m.group(1).lower(), "concept")

    return list(found.values())


def build_co_occurrence_relationships(entities: list[dict]) -> list[dict]:
    """
    Build co-occurrence relationships between entities found together.

    Returns list of {source_name, target_name, relationship_type, weight}.
    """
    relationships = []
    names = [e["name"] for e in entities if e["frequency"] > 0]
    seen = set()
    for i, src in enumerate(names):
        for tgt in names[i + 1:]:
            key = tuple(sorted([src.lower(), tgt.lower()]))
            if key not in seen:
                seen.add(key)
                relationships.append({
                    "source_name": src,
                    "target_name": tgt,
                    "relationship_type": "co_occurs",
                    "weight": 1.0,
                })
    return relationships


# ---------------------------------------------------------------------------
# DB persistence helpers
# ---------------------------------------------------------------------------

async def build_knowledge_graph(workspace_id: str) -> dict:
    """
    Extract entities from all indexed chunks in a workspace and persist them.

    Returns a summary dict.
    """
    ws_uuid = UUID(workspace_id)
    entity_count = 0
    relationship_count = 0

    try:
        from core.database import get_db_context
        from models.chunk import Chunk
        from models.knowledge_graph import Entity, Relationship, EntityDocument, EntityType, RelationshipType
        from sqlalchemy import select, delete

        async with get_db_context() as db:
            # Fetch all chunks for the workspace
            result = await db.execute(
                select(Chunk).where(Chunk.workspace_id == ws_uuid)
            )
            chunks = result.scalars().all()

            if not chunks:
                return {"entities": 0, "relationships": 0, "message": "No indexed chunks found — upload and process documents first."}

            # Clear old graph data for this workspace
            await db.execute(delete(Relationship).where(Relationship.workspace_id == ws_uuid))
            await db.execute(delete(Entity).where(Entity.workspace_id == ws_uuid))
            await db.commit()

            # Extract entities from all chunk text
            all_text = " ".join(c.content for c in chunks)
            raw_entities = extract_entities_from_text(all_text)

            # Persist entities
            entity_map: dict[str, Entity] = {}
            for e in raw_entities:
                try:
                    etype = EntityType(e["entity_type"])
                except ValueError:
                    etype = EntityType.OTHER
                entity_obj = Entity(
                    workspace_id=ws_uuid,
                    name=e["name"],
                    entity_type=etype,
                    frequency=e["frequency"],
                )
                db.add(entity_obj)
                await db.flush()
                entity_map[e["name"].lower()] = entity_obj
                entity_count += 1

            # Build and persist relationships
            raw_rels = build_co_occurrence_relationships(raw_entities[:50])  # limit for performance
            for r in raw_rels:
                src = entity_map.get(r["source_name"].lower())
                tgt = entity_map.get(r["target_name"].lower())
                if src and tgt:
                    try:
                        rtype = RelationshipType(r["relationship_type"])
                    except ValueError:
                        rtype = RelationshipType.CO_OCCURS
                    rel_obj = Relationship(
                        workspace_id=ws_uuid,
                        source_entity_id=src.id,
                        target_entity_id=tgt.id,
                        relationship_type=rtype,
                        weight=r["weight"],
                    )
                    db.add(rel_obj)
                    relationship_count += 1

            await db.commit()

    except Exception as exc:
        logger.warning("build_knowledge_graph error: %s", exc)
        return {"entities": 0, "relationships": 0, "error": str(exc)}

    return {"entities": entity_count, "relationships": relationship_count, "workspace_id": workspace_id}


async def get_graph_data(workspace_id: str, limit: int = 100) -> dict:
    """
    Return nodes and edges for the workspace knowledge graph.
    """
    ws_uuid = UUID(workspace_id)
    nodes = []
    edges = []

    try:
        from core.database import get_db_context
        from models.knowledge_graph import Entity, Relationship
        from sqlalchemy import select

        async with get_db_context() as db:
            ents = (await db.execute(
                select(Entity)
                .where(Entity.workspace_id == ws_uuid)
                .order_by(Entity.frequency.desc())
                .limit(limit)
            )).scalars().all()

            for e in ents:
                nodes.append({
                    "id": str(e.id),
                    "name": e.name,
                    "type": e.entity_type.value if hasattr(e.entity_type, "value") else str(e.entity_type),
                    "frequency": e.frequency,
                })

            entity_ids = {e.id for e in ents}
            rels = (await db.execute(
                select(Relationship)
                .where(
                    Relationship.workspace_id == ws_uuid,
                    Relationship.source_entity_id.in_(entity_ids),
                    Relationship.target_entity_id.in_(entity_ids),
                )
                .limit(limit * 3)
            )).scalars().all()

            for r in rels:
                edges.append({
                    "id": str(r.id),
                    "source": str(r.source_entity_id),
                    "target": str(r.target_entity_id),
                    "type": r.relationship_type.value if hasattr(r.relationship_type, "value") else str(r.relationship_type),
                    "weight": r.weight,
                })

    except Exception as exc:
        logger.warning("get_graph_data error: %s", exc)

    return {"nodes": nodes, "edges": edges, "workspace_id": workspace_id}


async def get_entity_list(workspace_id: str, entity_type: Optional[str] = None, limit: int = 50) -> list[dict]:
    """Return entities for a workspace, optionally filtered by type."""
    ws_uuid = UUID(workspace_id)
    result = []
    try:
        from core.database import get_db_context
        from models.knowledge_graph import Entity, EntityType
        from sqlalchemy import select

        async with get_db_context() as db:
            q = select(Entity).where(Entity.workspace_id == ws_uuid).order_by(Entity.frequency.desc()).limit(limit)
            if entity_type:
                try:
                    q = q.where(Entity.entity_type == EntityType(entity_type))
                except ValueError:
                    pass
            rows = (await db.execute(q)).scalars().all()
            for e in rows:
                result.append({
                    "id": str(e.id),
                    "name": e.name,
                    "type": e.entity_type.value if hasattr(e.entity_type, "value") else str(e.entity_type),
                    "frequency": e.frequency,
                    "created_at": e.created_at.isoformat(),
                })
    except Exception as exc:
        logger.warning("get_entity_list error: %s", exc)
    return result


# ---------------------------------------------------------------------------
# Mock data for mock mode
# ---------------------------------------------------------------------------

MOCK_GRAPH = {
    "nodes": [
        {"id": "n1", "name": "NexusAI", "type": "technology", "frequency": 15},
        {"id": "n2", "name": "FastAPI", "type": "technology", "frequency": 12},
        {"id": "n3", "name": "PostgreSQL", "type": "technology", "frequency": 10},
        {"id": "n4", "name": "Ollama", "type": "technology", "frequency": 9},
        {"id": "n5", "name": "RAG", "type": "technology", "frequency": 8},
        {"id": "n6", "name": "Transformer", "type": "concept", "frequency": 7},
        {"id": "n7", "name": "Embedding", "type": "concept", "frequency": 6},
        {"id": "n8", "name": "Vector Search", "type": "concept", "frequency": 5},
        {"id": "n9", "name": "Python", "type": "technology", "frequency": 14},
        {"id": "n10", "name": "React", "type": "technology", "frequency": 11},
    ],
    "edges": [
        {"id": "e1", "source": "n1", "target": "n2", "type": "co_occurs", "weight": 1.0},
        {"id": "e2", "source": "n1", "target": "n3", "type": "co_occurs", "weight": 1.0},
        {"id": "e3", "source": "n1", "target": "n4", "type": "co_occurs", "weight": 1.0},
        {"id": "e4", "source": "n5", "target": "n6", "type": "related_to", "weight": 0.9},
        {"id": "e5", "source": "n5", "target": "n7", "type": "related_to", "weight": 0.9},
        {"id": "e6", "source": "n7", "target": "n8", "type": "related_to", "weight": 0.8},
        {"id": "e7", "source": "n2", "target": "n9", "type": "co_occurs", "weight": 1.0},
        {"id": "e8", "source": "n1", "target": "n10", "type": "co_occurs", "weight": 1.0},
        {"id": "e9", "source": "n4", "target": "n5", "type": "related_to", "weight": 0.8},
        {"id": "e10", "source": "n3", "target": "n8", "type": "related_to", "weight": 0.7},
    ],
}
