"""
Knowledge Graph service: Phase 6.

Hybrid extraction pipeline:
1. Rule-based baseline (regex + keyword patterns) always runs. Fast, offline, deterministic.
2. LLM extraction path (Ollama) is optional. When available it produces richer entities and
   typed relationships with confidence scores. Falls back to the rule-based result if Ollama
   is unreachable or returns unparseable output.

Both paths produce the same output shape so callers never need to know which path ran.

Usage:
    entities = extract_entities_from_text(text)                        # rule-based only
    entities = await extract_entities_hybrid(text)                     # rule-based + optional LLM
    result   = await build_knowledge_graph(workspace_id, incremental)  # full pipeline
"""
import json
import re
from collections import defaultdict
from typing import Optional
from uuid import UUID

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Vocabulary tables
# ---------------------------------------------------------------------------

_KNOWN_PERSONS = {
    "alan turing", "geoffrey hinton", "yann lecun", "yoshua bengio",
    "andrej karpathy", "sam altman", "elon musk", "jeff dean",
}

_KNOWN_ORGS = {
    "openai", "google", "microsoft", "meta", "apple", "amazon", "deepmind",
    "anthropic", "hugging face", "nvidia", "ibm", "tesla", "spacex",
}

_KNOWN_LOCATIONS = {
    "new york", "san francisco", "london", "paris", "berlin", "tokyo",
    "silicon valley", "seattle", "boston", "cambridge", "beijing",
}

_KNOWN_PROJECTS = {
    "nexusai", "nexus ai", "chatgpt", "gpt-4", "claude", "gemini",
    "llama", "mistral", "bert", "transformer", "langchain", "llamaindex",
    "vscode", "pycharm",
}

_TECH_KEYWORDS: set[str] = {
    "python", "javascript", "typescript", "rust", "go", "java", "c++",
    "react", "vue", "angular", "fastapi", "django", "flask", "express",
    "postgresql", "pgvector", "mysql", "sqlite", "mongodb", "redis",
    "docker", "kubernetes", "terraform", "ansible", "nginx",
    "ollama", "llm", "gpt", "claude", "gemini", "mistral", "llama",
    "transformer", "bert", "embedding", "vector", "attention",
    "neural", "ai", "ml", "machine learning", "deep learning",
    "nlp", "natural language processing", "computer vision",
    "api", "rest", "graphql", "grpc", "websocket",
    "sql", "nosql", "orm", "sqlalchemy", "alembic",
    "git", "github", "gitlab", "ci", "cd",
    "aws", "azure", "gcp", "cloud", "serverless",
    "tensorflow", "pytorch", "jax", "keras", "scikit-learn",
    "huggingface", "langchain", "llamaindex", "pgvector",
    "linux", "unix", "bash", "powershell",
    "jwt", "oauth", "ssl", "tls", "https",
    "rag", "sse", "orm",
}

_CONCEPT_PATTERN = re.compile(
    r"\b(architecture|system|framework|platform|pipeline|workflow|algorithm|"
    r"model|network|database|index|search|retrieval|generation|inference|"
    r"training|fine.?tuning|evaluation|benchmark|dataset|corpus|embedding|"
    r"vector|similarity|classification|regression|clustering|segmentation|"
    r"attention|transformer|encoder|decoder|tokenizer|prompt)\b",
    re.IGNORECASE,
)

_PROPER_NOUN = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")
_ACRONYM = re.compile(r"\b([A-Z]{2,10})\b")
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")

_KNOWN_TECH_ACRONYMS = {
    "API", "LLM", "RAG", "NLP", "SQL", "GPU", "CPU", "DB", "AI", "ML",
    "NLU", "ASR", "TTS", "OCR", "CV", "RL", "GAN", "VAE", "RNN", "CNN",
    "BERT", "GPT", "JWT", "REST", "HTTP", "HTTPS", "SSL", "TLS", "GCP",
    "AWS", "CI", "CD", "ORM", "IDE", "SDK", "CLI", "UI", "UX", "SSE",
}


# ---------------------------------------------------------------------------
# Rule-based extraction (always runs)
# ---------------------------------------------------------------------------

def extract_entities_from_text(text: str) -> list[dict]:
    """
    Extract entities from plain text using rule-based patterns.

    Returns a list of dicts with keys:
        name          str   canonical display name
        entity_type   str   one of: person, organization, location, technology,
                            concept, date, topic, other
        frequency     int   occurrence count in this text
        confidence    float 0.0 to 1.0 (rule-based confidence for this path)
    """
    if not text or not text.strip():
        return []

    found: dict[str, dict] = {}  # lowercased name -> entry

    def _add(name: str, etype: str, confidence: float = 0.7) -> None:
        name = name.strip()
        if len(name) < 2:
            return
        key = name.lower()
        if key in found:
            found[key]["frequency"] += 1
        else:
            found[key] = {
                "name": name,
                "entity_type": etype,
                "frequency": 1,
                "confidence": confidence,
            }

    text_lower = text.lower()

    # Named persons (highest confidence because they come from a curated list)
    for person in _KNOWN_PERSONS:
        if person in text_lower:
            display = person.title()
            count = len(re.findall(r"\b" + re.escape(person) + r"\b", text_lower))
            key = person
            if key not in found:
                found[key] = {"name": display, "entity_type": "person", "frequency": count, "confidence": 0.95}
            else:
                found[key]["frequency"] += count

    # Known organisations
    for org in _KNOWN_ORGS:
        if org in text_lower:
            display = org.title()
            count = len(re.findall(r"\b" + re.escape(org) + r"\b", text_lower))
            key = org
            if key not in found:
                found[key] = {"name": display, "entity_type": "organization", "frequency": count, "confidence": 0.90}
            else:
                found[key]["frequency"] += count

    # Known locations
    for loc in _KNOWN_LOCATIONS:
        if loc in text_lower:
            display = loc.title()
            count = len(re.findall(r"\b" + re.escape(loc) + r"\b", text_lower))
            key = loc
            if key not in found:
                found[key] = {"name": display, "entity_type": "location", "frequency": count, "confidence": 0.90}
            else:
                found[key]["frequency"] += count

    # Known projects
    for proj in _KNOWN_PROJECTS:
        if proj in text_lower:
            display = proj.title()
            count = len(re.findall(r"\b" + re.escape(proj) + r"\b", text_lower))
            key = proj
            if key not in found:
                found[key] = {"name": display, "entity_type": "project", "frequency": count, "confidence": 0.90}
            else:
                found[key]["frequency"] += count

    # Technology keywords
    for kw in _TECH_KEYWORDS:
        if kw in text_lower:
            if len(kw) <= 3:
                count = len(re.findall(r"\b" + re.escape(kw) + r"\b", text_lower))
            else:
                count = text_lower.count(kw)
            if count > 0:
                # Preserve uppercase for short known acronyms (api, rag, llm, etc.)
                display = kw.upper() if len(kw) <= 4 and kw.isalpha() else (
                    kw.title() if " " not in kw else kw.title()
                )
                key = kw.lower()
                if key not in found:
                    found[key] = {
                        "name": display,
                        "entity_type": "technology",
                        "frequency": count,
                        "confidence": 0.85,
                    }
                else:
                    found[key]["frequency"] = count

    # Technology acronyms (must run before proper nouns to claim uppercase words)
    for m in _ACRONYM.finditer(text):
        word = m.group(1)
        if word in _KNOWN_TECH_ACRONYMS:
            _add(word, "technology", 0.80)
        elif len(word) >= 3:
            _add(word, "organization", 0.50)

    # Proper noun phrases — count all occurrences then add once with correct frequency
    proper_noun_counts: dict[str, int] = {}
    for m in _PROPER_NOUN.finditer(text):
        phrase = m.group(1)
        key = phrase.lower()
        proper_noun_counts[key] = proper_noun_counts.get(key, 0) + 1

    for phrase_lower, count in proper_noun_counts.items():
        # Skip if already captured by a higher-confidence path
        if phrase_lower not in found:
            # Find the original casing from the first match
            original = next(
                m.group(1) for m in _PROPER_NOUN.finditer(text)
                if m.group(1).lower() == phrase_lower
            )
            found[phrase_lower] = {
                "name": original,
                "entity_type": "concept",
                "frequency": count,
                "confidence": 0.55,
            }
        else:
            # Update frequency for proper nouns already in found (e.g. from known lists)
            found[phrase_lower]["frequency"] = max(
                found[phrase_lower]["frequency"], count
            )

    # Years
    for m in _YEAR.finditer(text):
        _add(m.group(1), "date", 0.95)

    # Concepts
    for m in _CONCEPT_PATTERN.finditer(text):
        _add(m.group(1).lower(), "concept", 0.75)

    return list(found.values())


def _infer_relationship_type(src_type: str, tgt_type: str) -> str:
    """
    Infer a semantic relationship type from two entity types.
    Falls back to co_occurs when no specific rule applies.
    """
    pair = frozenset([src_type, tgt_type])
    if "person" in pair and "organization" in pair:
        return "works_at"
    if "person" in pair and "project" in pair:
        return "created_by"
    if "person" in pair and "technology" in pair:
        return "uses"
    if "technology" in pair and "concept" in pair:
        return "related_to"
    if src_type == "technology" and tgt_type == "technology":
        return "depends_on"
    if "organization" in pair and "technology" in pair:
        return "uses"
    if "organization" in pair and "project" in pair:
        return "created_by"
    if "technology" in pair and "project" in pair:
        return "uses"
    if "concept" in pair and "technology" in pair:
        return "related_to"
    if "concept" in pair and "project" in pair:
        return "part_of"
    if src_type == "person" and tgt_type == "person":
        return "co_occurs"
    if src_type == "project" and tgt_type == "project":
        return "depends_on"
    return "co_occurs"


def build_co_occurrence_relationships(entities: list[dict]) -> list[dict]:
    """
    Build relationships between entities found in the same context.

    Uses semantic relationship typing when entity types allow it.
    Returns list of dicts with keys:
        source_name, target_name, relationship_type, weight, confidence
    """
    relationships = []
    seen: set[tuple] = set()
    for i, src in enumerate(entities):
        for tgt in entities[i + 1:]:
            key = tuple(sorted([src["name"].lower(), tgt["name"].lower()]))
            if key in seen:
                continue
            seen.add(key)
            rel_type = _infer_relationship_type(src["entity_type"], tgt["entity_type"])
            confidence = min(src.get("confidence", 0.7), tgt.get("confidence", 0.7))
            relationships.append({
                "source_name": src["name"],
                "target_name": tgt["name"],
                "relationship_type": rel_type,
                "weight": 1.0,
                "confidence": round(confidence, 3),
            })
    return relationships


# ---------------------------------------------------------------------------
# LLM extraction path (optional, Ollama)
# ---------------------------------------------------------------------------

_LLM_PROMPT = """\
Extract entities and relationships from the following text.

Return ONLY a JSON object — no markdown, no explanation.

Schema:
{
  "entities": [
    {"name": "...", "type": "person|organization|project|technology|concept|date|topic", "confidence": 0.0-1.0}
  ],
  "relationships": [
    {"source": "...", "target": "...", "type": "uses|depends_on|created_by|part_of|related_to|works_at|located_in|co_occurs", "confidence": 0.0-1.0}
  ]
}

Rules:
- Only include entities that appear literally in the text.
- Confidence reflects how certain you are that the entity/relationship is real.
- Minimum confidence 0.5 to include.
- Maximum 20 entities and 20 relationships.

Text:
"""


async def _extract_entities_llm(text: str, max_chars: int = 2000) -> Optional[dict]:
    """
    Call Ollama to extract entities and relationships from text.

    Returns parsed JSON dict on success, None on any failure (never raises).
    """
    try:
        import ollama as _ollama  # noqa: PLC0415

        client = _ollama.AsyncClient(
            host=settings.OLLAMA_BASE_URL,
            timeout=60.0,
        )
        snippet = text[:max_chars]
        response = await client.chat(
            model=settings.OLLAMA_GRAPH_MODEL,
            messages=[{"role": "user", "content": _LLM_PROMPT + snippet}],
            options={"temperature": 0.0, "num_predict": 1024},
        )
        raw = response.message.content.strip()

        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw.rstrip())

        parsed = json.loads(raw)
        parsed = _validate_llm_result(parsed, snippet)
        return parsed

    except (ImportError, ConnectionError, TimeoutError) as exc:
        logger.info("llm_extraction_skipped: Ollama not available (%s)", type(exc).__name__)
        return None
    except json.JSONDecodeError as exc:
        logger.warning("llm_extraction_parse_error: %s", exc)
        return None
    except Exception as exc:
        logger.warning("llm_extraction_failed: %s", exc)
        return None


def _validate_llm_result(result: Optional[dict], snippet: str) -> Optional[dict]:
    """
    Treat the LLM's JSON as untrusted data (prompt-injection floor).

    - Entities must literally occur in the source snippet.
    - Relationship endpoints must survive entity filtering.
    - Coerces/normalizes shapes; drops anything malformed instead of raising.
    """
    if not isinstance(result, dict):
        return None

    snippet_lower = snippet.lower()
    entities = []
    for e in result.get("entities", []) or []:
        if not isinstance(e, dict):
            continue
        name = str(e.get("name", "")).strip()
        if not name or len(name) > 200:
            continue
        if name.lower() not in snippet_lower:
            continue  # hallucinated / injected name: not in the source text
        try:
            confidence = float(e.get("confidence", 0.6))
        except (TypeError, ValueError):
            continue
        entities.append({
            "name": name,
            "type": str(e.get("type", "other")).lower()[:40],
            "confidence": min(max(confidence, 0.0), 1.0),
        })

    valid_names = {e["name"].lower() for e in entities}

    relationships = []
    for r in result.get("relationships", []) or []:
        if not isinstance(r, dict):
            continue
        src = str(r.get("source", "")).strip()
        tgt = str(r.get("target", "")).strip()
        if not src or not tgt:
            continue
        if src.lower() not in valid_names or tgt.lower() not in valid_names:
            continue
        try:
            confidence = float(r.get("confidence", 0.5))
        except (TypeError, ValueError):
            continue
        relationships.append({
            "source": src,
            "target": tgt,
            "type": str(r.get("type", "co_occurs")).lower()[:40],
            "confidence": min(max(confidence, 0.0), 1.0),
        })

    return {"entities": entities, "relationships": relationships}


def _merge_rule_and_llm(
    rule_entities: list[dict],
    llm_result: Optional[dict],
) -> tuple[list[dict], list[dict]]:
    """
    Merge rule-based entities with LLM-extracted ones.

    LLM entities are preferred when they overlap (higher confidence, richer types).
    Rule-based entries fill in anything the LLM missed.

    Returns (merged_entities, llm_relationships).
    """
    if not llm_result:
        return rule_entities, []

    merged: dict[str, dict] = {}

    # Seed with rule-based results
    for e in rule_entities:
        key = e["name"].lower()
        merged[key] = e

    # Overlay with LLM results (LLM wins on type and confidence)
    for e in llm_result.get("entities", []):
        name = str(e.get("name", "")).strip()
        etype = str(e.get("type", "other")).lower()
        try:
            conf = float(e.get("confidence", 0.7))
        except (TypeError, ValueError):
            continue  # malformed confidence: skip, never crash the graph build
        if not name or conf < 0.5:
            continue
        key = name.lower()
        if key in merged:
            # Keep LLM type if more specific, boost confidence
            merged[key]["entity_type"] = etype
            merged[key]["confidence"] = round(max(merged[key]["confidence"], conf), 3)
        else:
            merged[key] = {
                "name": name,
                "entity_type": etype,
                "frequency": 1,
                "confidence": round(conf, 3),
            }

    # Parse LLM relationships
    llm_rels = []
    for r in llm_result.get("relationships", []):
        src = str(r.get("source", "")).strip()
        tgt = str(r.get("target", "")).strip()
        rtype = str(r.get("type", "co_occurs")).lower()
        try:
            conf = float(r.get("confidence", 0.6))
        except (TypeError, ValueError):
            continue
        if not src or not tgt or conf < 0.5:
            continue
        llm_rels.append({
            "source_name": src,
            "target_name": tgt,
            "relationship_type": rtype,
            "weight": round(conf, 3),
            "confidence": round(conf, 3),
        })

    return list(merged.values()), llm_rels


async def extract_entities_hybrid(
    text: str,
    enable_llm: Optional[bool] = None,
) -> tuple[list[dict], list[dict]]:
    """
    Full hybrid extraction: rule-based baseline + optional LLM overlay.

    Returns (entities, relationships).
    Callers should use this when richer extraction is desired.
    """
    rule_entities = extract_entities_from_text(text)
    llm_enabled = (
        settings.OLLAMA_GRAPH_EXTRACTION_ENABLED
        if enable_llm is None
        else enable_llm
    )
    llm_result = await _extract_entities_llm(text) if llm_enabled else None
    entities, llm_rels = _merge_rule_and_llm(rule_entities, llm_result)

    if llm_rels:
        relationships = llm_rels
    else:
        relationships = build_co_occurrence_relationships(entities[:50])

    return entities, relationships


# ---------------------------------------------------------------------------
# DB persistence helpers
# ---------------------------------------------------------------------------

async def build_knowledge_graph(workspace_id: str, incremental: bool = False) -> dict:
    """
    Extract entities from all indexed chunks and persist the knowledge graph.

    When incremental=True, existing entities are updated rather than replaced.
    Returns a summary dict: {entities, relationships, workspace_id, message?}.
    """
    ws_uuid = UUID(workspace_id)
    entity_count = 0
    relationship_count = 0

    try:
        from core.database import get_db_context
        from models.chunk import Chunk
        from models.knowledge_graph import Entity, Relationship, EntityType, RelationshipType
        from sqlalchemy import select, delete

        async with get_db_context() as db:
            result = await db.execute(
                select(Chunk).where(Chunk.workspace_id == ws_uuid)
            )
            chunks = result.scalars().all()

            if not chunks:
                return {
                    "entities": 0,
                    "relationships": 0,
                    "message": "No indexed chunks found: upload and process documents first.",
                }

            if not incremental:
                await db.execute(delete(Relationship).where(Relationship.workspace_id == ws_uuid))
                await db.execute(delete(Entity).where(Entity.workspace_id == ws_uuid))
                await db.commit()

            # Extract per chunk: joining unrelated chunks into one text
            # would fabricate co-occurrence relationships between entities
            # that never shared a document, and would truncate the LLM
            # window to the first ~2000 chars of a 50-chunk batch.
            all_entities: dict[str, dict] = {}
            all_relationships: list[dict] = []

            for chunk in chunks:
                e_batch, r_batch = await extract_entities_hybrid(chunk.content)
                for e in e_batch:
                    key = e["name"].lower()
                    if key in all_entities:
                        all_entities[key]["frequency"] += e["frequency"]
                    else:
                        all_entities[key] = e
                all_relationships.extend(r_batch)

            # Persist entities
            entity_map: dict[str, object] = {}
            for entry in all_entities.values():
                try:
                    etype = EntityType(entry["entity_type"])
                except ValueError:
                    etype = EntityType.OTHER

                if incremental:
                    existing = (await db.execute(
                        select(Entity).where(
                            Entity.workspace_id == ws_uuid,
                            Entity.name == entry["name"],
                        )
                    )).scalar_one_or_none()
                    if existing:
                        existing.frequency += entry["frequency"]
                        existing.confidence = max(
                            getattr(existing, "confidence", 0.0),
                            entry.get("confidence", 0.7),
                        )
                        entity_map[entry["name"].lower()] = existing
                        entity_count += 1
                        continue

                entity_obj = Entity(
                    workspace_id=ws_uuid,
                    name=entry["name"],
                    entity_type=etype,
                    frequency=entry["frequency"],
                    confidence=entry.get("confidence", 0.7),
                )
                db.add(entity_obj)
                await db.flush()
                entity_map[entry["name"].lower()] = entity_obj
                entity_count += 1

            # Deduplicate and persist relationships
            seen_rels: set[tuple] = set()
            for r in all_relationships:
                src_key = r["source_name"].lower()
                tgt_key = r["target_name"].lower()
                rel_key = (src_key, tgt_key, r["relationship_type"])
                if rel_key in seen_rels:
                    continue
                seen_rels.add(rel_key)

                src_obj = entity_map.get(src_key)
                tgt_obj = entity_map.get(tgt_key)
                if not src_obj or not tgt_obj:
                    continue

                try:
                    rtype = RelationshipType(r["relationship_type"])
                except ValueError:
                    rtype = RelationshipType.CO_OCCURS

                rel_obj = Relationship(
                    workspace_id=ws_uuid,
                    source_entity_id=src_obj.id,
                    target_entity_id=tgt_obj.id,
                    relationship_type=rtype,
                    weight=r.get("weight", 1.0),
                    confidence=r.get("confidence", 0.6),
                )
                db.add(rel_obj)
                relationship_count += 1

            await db.commit()

    except (ValueError, AttributeError) as exc:
        logger.error("build_knowledge_graph_data_error: %s", exc)
        return {"entities": 0, "relationships": 0, "error": str(exc)}
    except Exception as exc:
        logger.error("build_knowledge_graph_db_error: %s", exc)
        return {"entities": 0, "relationships": 0, "error": str(exc)}

    return {
        "entities": entity_count,
        "relationships": relationship_count,
        "workspace_id": workspace_id,
    }


async def get_graph_data(workspace_id: str, limit: int = 100) -> dict:
    """Return nodes and edges for the workspace knowledge graph."""
    ws_uuid = UUID(workspace_id)
    nodes: list[dict] = []
    edges: list[dict] = []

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
                    "confidence": getattr(e, "confidence", 0.7),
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
                    "confidence": getattr(r, "confidence", 0.6),
                })

    except (ValueError, AttributeError) as exc:
        logger.error("get_graph_data_error: %s", exc)
    except Exception as exc:
        logger.error("get_graph_data_db_error: %s", exc)

    return {"nodes": nodes, "edges": edges, "workspace_id": workspace_id}


async def get_entity_list(
    workspace_id: str,
    entity_type: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """Return entities for a workspace, optionally filtered by type."""
    ws_uuid = UUID(workspace_id)
    result: list[dict] = []

    try:
        from core.database import get_db_context
        from models.knowledge_graph import Entity, EntityType
        from sqlalchemy import select

        async with get_db_context() as db:
            q = (
                select(Entity)
                .where(Entity.workspace_id == ws_uuid)
                .order_by(Entity.frequency.desc())
                .limit(limit)
            )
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
                    "confidence": getattr(e, "confidence", 0.7),
                    "created_at": e.created_at.isoformat(),
                })

    except (ValueError, AttributeError) as exc:
        logger.error("get_entity_list_error: %s", exc)
    except Exception as exc:
        logger.error("get_entity_list_db_error: %s", exc)

    return result


# ---------------------------------------------------------------------------
# Mock graph data for APP_MODE=mock
# ---------------------------------------------------------------------------

MOCK_GRAPH = {
    "nodes": [
        {"id": "n1",  "name": "NexusAI",           "type": "project",      "frequency": 15, "confidence": 0.95},
        {"id": "n2",  "name": "FastAPI",             "type": "technology",   "frequency": 12, "confidence": 0.90},
        {"id": "n3",  "name": "PostgreSQL",          "type": "technology",   "frequency": 10, "confidence": 0.90},
        {"id": "n4",  "name": "Ollama",              "type": "technology",   "frequency": 9,  "confidence": 0.90},
        {"id": "n5",  "name": "RAG",                 "type": "technology",   "frequency": 8,  "confidence": 0.85},
        {"id": "n6",  "name": "Transformer",         "type": "concept",      "frequency": 7,  "confidence": 0.80},
        {"id": "n7",  "name": "Embedding",           "type": "concept",      "frequency": 6,  "confidence": 0.80},
        {"id": "n8",  "name": "Vector Search",       "type": "concept",      "frequency": 5,  "confidence": 0.75},
        {"id": "n9",  "name": "Python",              "type": "technology",   "frequency": 14, "confidence": 0.90},
        {"id": "n10", "name": "React",               "type": "technology",   "frequency": 11, "confidence": 0.90},
        {"id": "n11", "name": "pgvector",            "type": "technology",   "frequency": 6,  "confidence": 0.90},
        {"id": "n12", "name": "Alembic",             "type": "technology",   "frequency": 4,  "confidence": 0.85},
    ],
    "edges": [
        {"id": "e1",  "source": "n1",  "target": "n2",  "type": "uses",        "weight": 1.0, "confidence": 0.90},
        {"id": "e2",  "source": "n1",  "target": "n3",  "type": "uses",        "weight": 1.0, "confidence": 0.90},
        {"id": "e3",  "source": "n1",  "target": "n4",  "type": "uses",        "weight": 1.0, "confidence": 0.90},
        {"id": "e4",  "source": "n5",  "target": "n6",  "type": "related_to",  "weight": 0.9, "confidence": 0.80},
        {"id": "e5",  "source": "n5",  "target": "n7",  "type": "related_to",  "weight": 0.9, "confidence": 0.80},
        {"id": "e6",  "source": "n7",  "target": "n8",  "type": "related_to",  "weight": 0.8, "confidence": 0.75},
        {"id": "e7",  "source": "n2",  "target": "n9",  "type": "depends_on",  "weight": 1.0, "confidence": 0.85},
        {"id": "e8",  "source": "n1",  "target": "n10", "type": "uses",        "weight": 1.0, "confidence": 0.90},
        {"id": "e9",  "source": "n4",  "target": "n5",  "type": "related_to",  "weight": 0.8, "confidence": 0.80},
        {"id": "e10", "source": "n3",  "target": "n11", "type": "depends_on",  "weight": 0.9, "confidence": 0.85},
        {"id": "e11", "source": "n3",  "target": "n12", "type": "co_occurs",   "weight": 0.7, "confidence": 0.70},
        {"id": "e12", "source": "n5",  "target": "n8",  "type": "part_of",     "weight": 0.9, "confidence": 0.80},
    ],
}

