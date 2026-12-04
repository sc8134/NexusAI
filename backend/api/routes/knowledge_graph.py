"""
Knowledge Graph routes — Phase 6.

POST  /knowledge-graph/{workspace_id}/build  — extract entities from all chunks
GET   /knowledge-graph/{workspace_id}/graph  — get nodes + edges for visualisation
GET   /knowledge-graph/{workspace_id}/entities — list entities (filterable by type)
DELETE /knowledge-graph/{workspace_id}       — clear graph for workspace
"""
import logging
from typing import Optional

from fastapi import APIRouter, Query

from core.mode import is_mock_mode

router = APIRouter(prefix="/knowledge-graph", tags=["Knowledge Graph"])
logger = logging.getLogger("nexusai.knowledge_graph")


@router.post("/{workspace_id}/build")
async def build_graph(workspace_id: str):
    """Extract entities from all indexed document chunks and build the graph."""
    if is_mock_mode():
        return {
            "entities": 10,
            "relationships": 10,
            "workspace_id": workspace_id,
            "message": "Mock graph built — upload real documents and switch to real mode for live extraction.",
        }
    from services.knowledge_graph import build_knowledge_graph
    return await build_knowledge_graph(workspace_id)


@router.get("/{workspace_id}/graph")
async def get_graph(workspace_id: str, limit: int = Query(100, ge=1, le=500)):
    """Return nodes and edges for the workspace knowledge graph."""
    if is_mock_mode():
        from services.knowledge_graph import MOCK_GRAPH
        return {**MOCK_GRAPH, "workspace_id": workspace_id}
    from services.knowledge_graph import get_graph_data
    return await get_graph_data(workspace_id, limit=limit)


@router.get("/{workspace_id}/entities")
async def list_entities(
    workspace_id: str,
    entity_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """List entities for a workspace, optionally filtered by type."""
    if is_mock_mode():
        from services.knowledge_graph import MOCK_GRAPH
        nodes = MOCK_GRAPH["nodes"]
        if entity_type:
            nodes = [n for n in nodes if n["type"] == entity_type]
        return {"entities": nodes[:limit], "total": len(nodes)}
    from services.knowledge_graph import get_entity_list
    entities = await get_entity_list(workspace_id, entity_type=entity_type, limit=limit)
    return {"entities": entities, "total": len(entities)}


@router.delete("/{workspace_id}", status_code=204)
async def clear_graph(workspace_id: str):
    """Remove all graph data for a workspace."""
    if is_mock_mode():
        return
    try:
        from core.database import get_db_context
        from models.knowledge_graph import Entity, Relationship
        from sqlalchemy import delete
        import uuid as _uuid
        ws_uuid = _uuid.UUID(workspace_id)
        async with get_db_context() as db:
            await db.execute(delete(Relationship).where(Relationship.workspace_id == ws_uuid))
            await db.execute(delete(Entity).where(Entity.workspace_id == ws_uuid))
            await db.commit()
    except Exception as exc:
        logger.warning("clear_graph error: %s", exc)
