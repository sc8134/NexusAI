"""
Unified Retrieval Service: Task 2.

Combines vector search with knowledge graph traversal for multi-hop retrieval.

Pipeline:
1. Semantic/hybrid vector search for relevant document chunks
2. Extract entities from query to find relevant graph nodes
3. Expand 1-2 hops in knowledge graph from seed entities
4. Merge and rank chunks + graph context
5. Return unified context with citations
"""
import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional
from uuid import UUID

from core.config import settings
from core.logging import get_logger
from models.chunk import Chunk
from models.document import Document
from models.knowledge_graph import Entity, Relationship
from services.vector_search import (
    get_vector_search_service,
    VectorSearchService,
    SearchResult,
    SearchResponse,
    SearchConfig,
)
from services.knowledge_graph import get_graph_data, get_entity_list

logger = get_logger(__name__)


@dataclass
class UnifiedConfig:
    """Configuration for unified retrieval."""
    # Vector search
    vector_search_type: str = "hybrid"  # semantic, keyword, hybrid
    vector_limit: int = 10
    similarity_threshold: float = 0.0

    # Graph expansion
    graph_hops: int = 2
    graph_entity_limit: int = 20
    graph_edge_limit: int = 50

    # Merging/ranking
    chunk_weight: float = 0.6
    graph_weight: float = 0.4
    max_context_tokens: int = 4000
    max_chunks: int = 5
    max_graph_entities: int = 10

    # Fallback
    enable_graph: bool = True
    enable_vector: bool = True


@dataclass
class GraphContext:
    """Graph context for a query."""
    entities: list[dict]
    relationships: list[dict]
    seed_entities: list[str]  # entity names that matched the query


@dataclass
class UnifiedContext:
    """Unified context combining chunks and graph."""
    chunks: list[SearchResult]
    graph: GraphContext
    total_tokens: int
    citations: list[dict]  # Unified citations for LLM


@dataclass
class UnifiedResponse:
    """Response from unified retrieval."""
    context: UnifiedContext
    query: str
    vector_latency_ms: float
    graph_latency_ms: float
    merge_latency_ms: float
    total_latency_ms: float


class UnifiedRetrievalService:
    """
    Unified retrieval combining vector search and knowledge graph traversal.

    Key features:
    - Multi-hop graph expansion from query-matched entities
    - Weighted merging of chunk and graph relevance
    - Citation preservation for both sources
    - Graceful degradation when graph/vector unavailable
    """

    def __init__(
        self,
        vector_search: Optional[VectorSearchService] = None,
        config: Optional[UnifiedConfig] = None,
    ):
        self.vector_search = vector_search or get_vector_search_service()
        self.config = config or UnifiedConfig()

    async def retrieve(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]] = None,
        config: Optional[UnifiedConfig] = None,
    ) -> UnifiedResponse:
        """
        Perform unified retrieval for a query.

        Args:
            query: User's question
            workspace_id: Workspace to search in
            document_ids: Optional document filter
            config: Optional config override

        Returns:
            UnifiedResponse with merged context
        """
        cfg = config or self.config
        total_start = time.perf_counter()

        # Run vector search and graph retrieval concurrently.
        vector_task = self._vector_search(query, workspace_id, document_ids, cfg) if cfg.enable_vector else None
        graph_task = self._graph_retrieve(query, workspace_id, cfg) if cfg.enable_graph else None

        async def run_vector_search():
            if vector_task is None:
                return None, 0.0
            start = time.perf_counter()
            try:
                result = await vector_task
            except Exception as exc:
                logger.warning("vector_search_failed: %s", exc)
                result = None
            return result, (time.perf_counter() - start) * 1000

        async def run_graph_retrieval():
            if graph_task is None:
                return None, 0.0
            start = time.perf_counter()
            try:
                result = await graph_task
            except Exception as exc:
                logger.warning("graph_retrieve_failed: %s", exc)
                result = None
            return result, (time.perf_counter() - start) * 1000

        (vector_response, vector_latency), (graph_context, graph_latency) = await asyncio.gather(
            run_vector_search(),
            run_graph_retrieval(),
        )

        # Merge and rank
        merge_start = time.perf_counter()
        unified_context = self._merge_contexts(
            query=query,
            vector_response=vector_response,
            graph_context=graph_context,
            cfg=cfg,
        )
        merge_latency = (time.perf_counter() - merge_start) * 1000

        total_latency = (time.perf_counter() - total_start) * 1000

        logger.info(
            "unified_retrieval_completed",
            workspace_id=str(workspace_id),
            query=query[:50],
            vector_chunks=len(vector_response.results) if vector_response else 0,
            graph_entities=len(graph_context.entities) if graph_context else 0,
            graph_relationships=len(graph_context.relationships) if graph_context else 0,
            total_latency_ms=round(total_latency, 2),
        )

        return UnifiedResponse(
            context=unified_context,
            query=query,
            vector_latency_ms=vector_latency,
            graph_latency_ms=graph_latency,
            merge_latency_ms=merge_latency,
            total_latency_ms=total_latency,
        )

    async def _vector_search(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]],
        cfg: UnifiedConfig,
    ) -> SearchResponse:
        """Run vector search."""
        return await self.vector_search.search(
            query=query,
            workspace_id=workspace_id,
            search_type=cfg.vector_search_type,
            limit=cfg.vector_limit,
            document_ids=document_ids,
            similarity_threshold=cfg.similarity_threshold,
        )

    async def _graph_retrieve(
        self,
        query: str,
        workspace_id: UUID,
        cfg: UnifiedConfig,
    ) -> GraphContext:
        """
        Retrieve relevant graph context.

        Strategy:
        1. Get all entities for workspace
        2. Find seed entities matching query (name overlap, fuzzy)
        3. Expand N hops from seeds
        4. Return subgraph with confidence scores
        """
        try:
            # Get all entities (with type info)
            all_entities = await get_entity_list(
                str(workspace_id),
                limit=cfg.graph_entity_limit * 3,  # Fetch more for filtering
            )

            # Get full graph data for edges
            graph_data = await get_graph_data(str(workspace_id), limit=cfg.graph_edge_limit * 3)

            # Build lookup maps
            entity_by_id = {e["id"]: e for e in all_entities}
            entity_by_name = {e["name"].lower(): e for e in all_entities}

            edges = graph_data.get("edges", [])

            # Find seed entities - match query terms to entity names
            query_lower = query.lower()
            query_terms = set(query_lower.split())

            seed_entities = []
            for entity in all_entities:
                name_lower = entity["name"].lower()
                # Direct name match or significant term overlap
                if name_lower in query_lower:
                    seed_entities.append(entity)
                else:
                    entity_terms = set(name_lower.split())
                    if entity_terms & query_terms:
                        # At least one term overlaps
                        overlap = len(entity_terms & query_terms) / max(len(entity_terms), 1)
                        if overlap >= 0.3:  # 30% term overlap threshold
                            seed_entities.append(entity)

            # Deduplicate seeds
            seen_seeds = set()
            unique_seeds = []
            for e in seed_entities:
                if e["id"] not in seen_seeds:
                    seen_seeds.add(e["id"])
                    unique_seeds.append(e)
            seed_entities = unique_seeds[:cfg.graph_entity_limit]

            if not seed_entities:
                return GraphContext(entities=[], relationships=[], seed_entities=[])

            # Expand graph from seeds (BFS up to N hops)
            expanded_entities = {e["id"]: e for e in seed_entities}
            expanded_edges = []
            seed_ids = {e["id"] for e in seed_entities}

            # Build adjacency for traversal
            adj_out = {}
            adj_in = {}
            for edge in edges:
                src, tgt = edge["source"], edge["target"]
                adj_out.setdefault(src, []).append(edge)
                adj_in.setdefault(tgt, []).append(edge)

            # BFS expansion
            frontier = list(seed_ids)
            visited = set(seed_ids)
            seen_edges: set[tuple] = set()

            for hop in range(cfg.graph_hops):
                next_frontier = []
                for node_id in frontier:
                    # Outgoing edges
                    for edge in adj_out.get(node_id, []):
                        edge_key = (
                            edge.get("id"),
                            edge["source"],
                            edge["target"],
                            edge["type"],
                        )
                        if edge_key not in seen_edges and edge["target"] in entity_by_id:
                            seen_edges.add(edge_key)
                            expanded_edges.append(edge)
                        if edge["target"] in entity_by_id and edge["target"] not in visited:
                            visited.add(edge["target"])
                            expanded_entities[edge["target"]] = entity_by_id[edge["target"]]
                            next_frontier.append(edge["target"])

                    # Incoming edges
                    for edge in adj_in.get(node_id, []):
                        edge_key = (
                            edge.get("id"),
                            edge["source"],
                            edge["target"],
                            edge["type"],
                        )
                        if edge_key not in seen_edges and edge["source"] in entity_by_id:
                            seen_edges.add(edge_key)
                            expanded_edges.append(edge)
                        if edge["source"] in entity_by_id and edge["source"] not in visited:
                            visited.add(edge["source"])
                            expanded_entities[edge["source"]] = entity_by_id[edge["source"]]
                            next_frontier.append(edge["source"])

                frontier = next_frontier
                if not frontier:
                    break

            # Limit results
            limited_entities = list(expanded_entities.values())[:cfg.graph_entity_limit]
            limited_edges = expanded_edges[:cfg.graph_edge_limit]

            return GraphContext(
                entities=limited_entities,
                relationships=limited_edges,
                seed_entities=[e["name"] for e in seed_entities],
            )

        except Exception as exc:
            logger.warning("graph_retrieve_failed: %s", exc)
            return GraphContext(entities=[], relationships=[], seed_entities=[])

    def _merge_contexts(
        self,
        query: str,
        vector_response: Optional[SearchResponse],
        graph_context: Optional[GraphContext],
        cfg: UnifiedConfig,
    ) -> UnifiedContext:
        """
        Merge vector search results and graph context into unified context.

        Ranking strategy:
        - Vector chunks scored by search score * chunk_weight
        - Graph entities scored by (confidence * frequency) * graph_weight
        - Graph edges provide relationship context for entities
        """
        chunks = vector_response.results if vector_response else []
        graph_entities = graph_context.entities if graph_context else []
        graph_relationships = graph_context.relationships if graph_context else []

        # Score chunks (already ranked by vector search)
        scored_chunks = []
        for i, chunk in enumerate(chunks[:cfg.max_chunks]):
            score = chunk.score * cfg.chunk_weight
            scored_chunks.append({
                "type": "chunk",
                "data": chunk,
                "score": score,
                "rank": i + 1,
            })

        # Score graph entities
        scored_entities = []
        for i, entity in enumerate(graph_entities[:cfg.max_graph_entities]):
            # Score based on confidence and frequency
            base_score = entity.get("confidence", 0.5) * min(entity.get("frequency", 1) / 10, 1.0)
            # Boost if entity was a seed
            if entity["name"] in (graph_context.seed_entities if graph_context else []):
                base_score *= 1.5
            score = base_score * cfg.graph_weight
            scored_entities.append({
                "type": "entity",
                "data": entity,
                "score": score,
                "rank": i + 1,
            })

        # Sort all by score
        all_scored = scored_chunks + scored_entities
        all_scored.sort(key=lambda x: x["score"], reverse=True)

        # Build unified citations
        citations = []
        for item in all_scored:
            if item["type"] == "chunk":
                result = item["data"]
                # Handle both SearchResult (has .chunk) and direct chunk objects
                chunk_obj = result.chunk if hasattr(result, "chunk") else result
                citations.append({
                    "type": "document",
                    "source": result.document.original_filename,
                    "chunk_index": getattr(chunk_obj, "chunk_index", 0),
                    "score": round(item["score"], 4),
                    "content_preview": chunk_obj.content[:200],
                })
            else:
                entity = item["data"]
                citations.append({
                    "type": "entity",
                    "source": entity["name"],
                    "entity_type": entity["type"],
                    "score": round(item["score"], 4),
                    "confidence": entity.get("confidence", 0.5),
                    "frequency": entity.get("frequency", 1),
                })

        # Estimate tokens
        total_tokens = 0
        for chunk in chunks[:cfg.max_chunks]:
            total_tokens += chunk.chunk.token_count or max(1, len(chunk.chunk.content) // 4)
        for entity in graph_entities[:cfg.max_graph_entities]:
            total_tokens += len(entity["name"]) // 4 + 20  # Rough estimate

        return UnifiedContext(
            chunks=chunks[:cfg.max_chunks],
            graph=graph_context or GraphContext(entities=[], relationships=[], seed_entities=[]),
            total_tokens=min(total_tokens, cfg.max_context_tokens),
            citations=citations,
        )

    def build_context_string(self, unified_context: UnifiedContext, max_tokens: int = 4000) -> tuple[str, list[dict]]:
        """
        Build a context string for LLM from unified context.

        Returns:
            (context_string, citations_used)
        """
        parts = []
        citations_used = []
        current_tokens = 0

        # Add document chunks first (higher priority)
        for chunk in unified_context.chunks:
            chunk_tokens = chunk.chunk.token_count or max(1, len(chunk.chunk.content) // 4)
            if current_tokens + chunk_tokens > max_tokens:
                break

            parts.append(
                f"[Document: {chunk.document.original_filename}, "
                f"Chunk {chunk.chunk.chunk_index}, Score: {chunk.score:.3f}]\n"
                f"{chunk.chunk.content}\n"
            )
            citations_used.append({
                "type": "document",
                "document": chunk.document.original_filename,
                "chunk_index": chunk.chunk.chunk_index,
                "score": round(chunk.score, 4),
            })
            current_tokens += chunk_tokens

        # Add graph entities and relationships
        if unified_context.graph.entities:
            entity_lines = []
            for entity in unified_context.graph.entities[:10]:
                entity_lines.append(
                    f"- {entity['name']} ({entity['type']}, confidence: {entity.get('confidence', 0.5):.2f}, freq: {entity.get('frequency', 1)})"
                )

            if unified_context.graph.relationships:
                rel_lines = []
                for rel in unified_context.graph.relationships[:15]:
                    src = next((e for e in unified_context.graph.entities if e["id"] == rel["source"]), None)
                    tgt = next((e for e in unified_context.graph.entities if e["id"] == rel["target"]), None)
                    if src and tgt:
                        rel_lines.append(f"  {src['name']} --{rel['type']}--> {tgt['name']} (conf: {rel.get('confidence', 0.5):.2f})")
                if rel_lines:
                    entity_lines.append("Relationships:")
                    entity_lines.extend(rel_lines)

            graph_text = "Knowledge Graph Context:\n" + "\n".join(entity_lines) + "\n"
            graph_tokens = len(graph_text) // 4

            if current_tokens + graph_tokens <= max_tokens:
                parts.append(graph_text)
                citations_used.extend([
                    {"type": "entity", "name": e["name"], "entity_type": e["type"]}
                    for e in unified_context.graph.entities[:10]
                ])

        return "\n---\n".join(parts), citations_used


# Singleton instance
_unified_retrieval_service: Optional[UnifiedRetrievalService] = None


def get_unified_retrieval_service(
    vector_search: Optional[VectorSearchService] = None,
    config: Optional[UnifiedConfig] = None,
) -> UnifiedRetrievalService:
    """Get or create the global unified retrieval service instance."""
    global _unified_retrieval_service
    if _unified_retrieval_service is None:
        _unified_retrieval_service = UnifiedRetrievalService(vector_search, config)
    return _unified_retrieval_service