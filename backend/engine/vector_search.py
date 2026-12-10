"""
Vector search service with pgvector (PostgreSQL) and fallback for SQLite.

Provides semantic search, hybrid search (semantic + keyword), and filtering.
"""
import asyncio
import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlalchemy import select, func, text, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.config import settings
from core.database import get_db_context
from core.logging import get_logger
from models.chunk import Chunk
from models.document import Document
from engine.embeddings import get_embedding_service, EmbeddingService

logger = get_logger(__name__)

_SEARCH_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "does", "for",
    "from", "how", "in", "is", "it", "of", "on", "or", "that", "the", "this",
    "to", "was", "what", "when", "where", "which", "who", "why", "with",
}


def _search_tokens(text_value: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9_]+", text_value.lower())
        if token not in _SEARCH_STOP_WORDS
    ]


def _bm25_scores(query: str, documents: list[str]) -> list[float]:
    """Rank candidate text locally using BM25 without an embedding model."""
    query_terms = set(_search_tokens(query))
    tokenized_documents = [_search_tokens(document) for document in documents]
    if not query_terms or not tokenized_documents:
        return [0.0] * len(documents)

    average_length = sum(map(len, tokenized_documents)) / len(tokenized_documents) or 1.0
    document_frequency = {
        term: sum(term in tokens for tokens in tokenized_documents)
        for term in query_terms
    }
    scores = []
    for tokens in tokenized_documents:
        term_frequency = Counter(tokens)
        score = 0.0
        for term in query_terms:
            frequency = term_frequency[term]
            if not frequency:
                continue
            inverse_document_frequency = math.log(
                1 + (len(tokenized_documents) - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            length_normalization = 1.5 * (
                1 - 0.75 + 0.75 * len(tokens) / average_length
            )
            score += inverse_document_frequency * (
                frequency * (1.5 + 1) / (frequency + length_normalization)
            )
        scores.append(score)
    return scores


# Check if pgvector is available
is_sqlite = settings.DATABASE_URL.startswith("sqlite")
if not is_sqlite:
    try:
        from pgvector.sqlalchemy import Vector
        HAS_PGVECTOR = True
    except ImportError:
        HAS_PGVECTOR = False
else:
    HAS_PGVECTOR = False


@dataclass
class SearchConfig:
    """Configuration for vector search."""
    # Search parameters
    default_limit: int = 10
    max_limit: int = 100
    similarity_threshold: float = 0.0  # Minimum cosine similarity (0-1)
    
    # Hybrid search weights
    semantic_weight: float = 0.7
    keyword_weight: float = 0.3
    
    # HNSW index parameters (for index creation)
    hnsw_m: int = 16
    hnsw_ef_construction: int = 64
    hnsw_ef_search: int = 40
    
    # Reranking
    enable_rerank: bool = True
    rerank_top_k: int = 50  # Fetch more for reranking
    enable_semantic: bool = False  # Ollama embeddings are an optional enhancement


@dataclass
class SearchResult:
    """Single search result."""
    chunk: Chunk
    document: Document
    score: float
    search_type: str  # "semantic", "keyword", "hybrid"
    rank: int


@dataclass
class SearchResponse:
    """Search response with results and metadata."""
    results: list[SearchResult]
    total_found: int
    query: str
    search_type: str
    latency_ms: float
    embedding_latency_ms: float = 0.0


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Calculate cosine similarity between two vectors."""
    if len(a) != len(b):
        return 0.0
    
    dot_product = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    
    if norm_a == 0 or norm_b == 0:
        return 0.0
    
    return dot_product / (norm_a * norm_b)


class VectorSearchService:
    """
    Vector search service with pgvector (PostgreSQL) or fallback (SQLite).
    
    Supports:
    - Pure semantic search (cosine similarity)
    - Keyword search (pg_trgm for PostgreSQL, simple text for SQLite)
    - Hybrid search (weighted combination)
    - Filtering by workspace, document, metadata
    - HNSW index management (PostgreSQL only)
    """
    
    def __init__(
        self, 
        config: Optional[SearchConfig] = None,
        embedding_service: Optional[EmbeddingService] = None
    ):
        self.config = config or SearchConfig(
            enable_semantic=settings.OLLAMA_EMBEDDINGS_ENABLED
        )
        self.embedding_service = embedding_service or get_embedding_service()
    
    async def semantic_search(
        self,
        query: str,
        workspace_id: UUID,
        limit: int = 10,
        document_ids: Optional[list[UUID]] = None,
        similarity_threshold: Optional[float] = None,
        db: Optional[AsyncSession] = None,
    ) -> SearchResponse:
        """
        Perform pure semantic (vector) search.
        
        Args:
            query: Search query text
            workspace_id: Workspace to search in
            limit: Maximum results to return
            document_ids: Optional list of document IDs to filter
            similarity_threshold: Minimum cosine similarity (0-1)
            db: Database session (creates new if not provided)
            
        Returns:
            SearchResponse with results
        """
        import time
        start_time = time.perf_counter()
        
        # Generate query embedding
        embed_start = time.perf_counter()
        query_embedding = await self.embedding_service.embed_query(query)
        embed_latency = (time.perf_counter() - embed_start) * 1000
        
        # Execute search
        async with get_db_context() as session:
            if HAS_PGVECTOR and not is_sqlite:
                results = await self._semantic_search_pgvector(
                    session=session,
                    query_embedding=query_embedding,
                    workspace_id=workspace_id,
                    limit=min(limit, self.config.max_limit),
                    document_ids=document_ids,
                    similarity_threshold=similarity_threshold or self.config.similarity_threshold,
                )
            else:
                results = await self._semantic_search_sqlite(
                    session=session,
                    query_embedding=query_embedding,
                    workspace_id=workspace_id,
                    limit=min(limit, self.config.max_limit),
                    document_ids=document_ids,
                    similarity_threshold=similarity_threshold or self.config.similarity_threshold,
                )
        
        total_latency = (time.perf_counter() - start_time) * 1000
        
        return SearchResponse(
            results=results,
            total_found=len(results),
            query=query,
            search_type="semantic",
            latency_ms=total_latency,
            embedding_latency_ms=embed_latency,
        )
    
    async def _semantic_search_pgvector(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        workspace_id: UUID,
        limit: int,
        document_ids: Optional[list[UUID]] = None,
        similarity_threshold: float = 0.0,
    ) -> list[SearchResult]:
        """Execute semantic search using pgvector."""
        cosine_dist = Chunk.embedding.cosine_distance(query_embedding).label("cosine_dist")

        stmt = (
            select(Chunk, Document, cosine_dist)
            .join(Document, Chunk.document_id == Document.id)
            .where(
                and_(
                    Chunk.workspace_id == workspace_id,
                    Chunk.embedding.is_not(None),
                )
            )
        )

        if document_ids:
            stmt = stmt.where(Chunk.document_id.in_(document_ids))

        # Apply similarity threshold as distance threshold
        if similarity_threshold > 0:
            distance_threshold = 1.0 - similarity_threshold
            stmt = stmt.where(cosine_dist < distance_threshold)

        # Order by distance ascending (closest = most similar first)
        stmt = stmt.order_by(cosine_dist)
        stmt = stmt.limit(limit)

        result = await session.execute(stmt)
        rows = result.all()

        search_results = []
        for rank, (chunk, document, dist) in enumerate(rows, 1):
            # Convert distance to similarity score (clamp to [0, 1])
            score = max(0.0, min(1.0, 1.0 - float(dist)))
            search_results.append(SearchResult(
                chunk=chunk,
                document=document,
                score=score,
                search_type="semantic",
                rank=rank,
            ))

        return search_results
    
    async def _semantic_search_sqlite(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        workspace_id: UUID,
        limit: int,
        document_ids: Optional[list[UUID]] = None,
        similarity_threshold: float = 0.0,
    ) -> list[SearchResult]:
        """Execute semantic search in SQLite by computing similarity in Python."""
        stmt = (
            select(Chunk, Document)
            .join(Document, Chunk.document_id == Document.id)
            .where(
                and_(
                    Chunk.workspace_id == workspace_id,
                    Chunk.embedding.is_not(None),
                )
            )
        )

        if document_ids:
            stmt = stmt.where(Chunk.document_id.in_(document_ids))

        # No arbitrary pre-limit: score every chunk in the workspace so the
        # best matches actually surface. This path is O(workspace) in Python
        # by design and is off by default (enable_semantic=False on SQLite
        # deployments without pgvector).
        result = await session.execute(stmt)
        rows = result.all()

        # Compute similarity in Python
        scored_chunks = []
        for chunk, document in rows:
            if chunk.embedding:
                try:
                    # Embedding is stored as JSON string in SQLite
                    if isinstance(chunk.embedding, str):
                        embedding = json.loads(chunk.embedding)
                    else:
                        embedding = chunk.embedding
                    
                    similarity = cosine_similarity(query_embedding, embedding)
                    
                    if similarity >= similarity_threshold:
                        scored_chunks.append((chunk, document, similarity))
                except Exception:
                    continue

        # Sort by similarity descending
        scored_chunks.sort(key=lambda x: x[2], reverse=True)
        
        search_results = []
        for rank, (chunk, document, similarity) in enumerate(scored_chunks[:limit], 1):
            search_results.append(SearchResult(
                chunk=chunk,
                document=document,
                score=similarity,
                search_type="semantic",
                rank=rank,
            ))

        return search_results
    
    async def keyword_search(
        self,
        query: str,
        workspace_id: UUID,
        limit: int = 10,
        document_ids: Optional[list[UUID]] = None,
        db: Optional[AsyncSession] = None,
    ) -> SearchResponse:
        """
        Perform keyword search.
        
        Args:
            query: Search query text
            workspace_id: Workspace to search in
            limit: Maximum results to return
            document_ids: Optional list of document IDs to filter
            db: Database session
            
        Returns:
            SearchResponse with results
        """
        import time
        start_time = time.perf_counter()
        search_terms = _search_tokens(query)
        if not search_terms:
            return SearchResponse(
                results=[],
                total_found=0,
                query=query,
                search_type="keyword",
                latency_ms=0.0,
            )
        
        async with get_db_context() as session:
            if HAS_PGVECTOR and not is_sqlite:
                # Use pg_trgm similarity for PostgreSQL
                stmt = (
                    select(Chunk, Document, func.similarity(Chunk.content, query).label("sim"))
                    .join(Document, Chunk.document_id == Document.id)
                    .where(
                        and_(
                            Chunk.workspace_id == workspace_id,
                            func.similarity(Chunk.content, query) > 0.1,
                        )
                    )
                )
            else:
                # Simple keyword search for SQLite using LIKE
                conditions = []
                for term in search_terms:
                    conditions.append(func.lower(Chunk.content).like(f"%{term}%"))
                
                stmt = (
                    select(Chunk, Document)
                    .join(Document, Chunk.document_id == Document.id)
                    .where(
                        and_(
                            Chunk.workspace_id == workspace_id,
                            or_(*conditions),
                        )
                    )
                )
            
            if document_ids:
                stmt = stmt.where(Chunk.document_id.in_(document_ids))
            
            if HAS_PGVECTOR and not is_sqlite:
                stmt = stmt.order_by(text("sim DESC"))
            
            candidate_limit = min(
                max(limit, self.config.rerank_top_k),
                self.config.max_limit,
            )
            stmt = stmt.limit(candidate_limit)
            
            result = await session.execute(stmt)
            rows = result.all()
            
            raw_results = []
            if HAS_PGVECTOR and not is_sqlite:
                for chunk, document, similarity in rows:
                    raw_results.append(SearchResult(
                        chunk=chunk,
                        document=document,
                        score=max(0.0, float(similarity)),
                        search_type="keyword",
                        rank=0,
                    ))
            else:
                for chunk, document in rows:
                    raw_results.append(SearchResult(
                        chunk=chunk,
                        document=document,
                        score=0.0,
                        search_type="keyword",
                        rank=0,
                    ))

            bm25_scores = _bm25_scores(
                query,
                [result.chunk.content for result in raw_results],
            )
            for result, score in zip(raw_results, bm25_scores):
                result.score += score
            raw_results.sort(key=lambda result: result.score, reverse=True)
            search_results = raw_results[:min(limit, self.config.max_limit)]
            for rank, result in enumerate(search_results, 1):
                result.rank = rank
        
        total_latency = (time.perf_counter() - start_time) * 1000
        
        return SearchResponse(
            results=search_results,
            total_found=len(search_results),
            query=query,
            search_type="keyword",
            latency_ms=total_latency,
        )
    
    async def hybrid_search(
        self,
        query: str,
        workspace_id: UUID,
        limit: int = 10,
        document_ids: Optional[list[UUID]] = None,
        semantic_weight: Optional[float] = None,
        keyword_weight: Optional[float] = None,
        similarity_threshold: Optional[float] = None,
        db: Optional[AsyncSession] = None,
    ) -> SearchResponse:
        """
        Perform hybrid search combining semantic and keyword search.
        
        Uses Reciprocal Rank Fusion (RRF) for combining results.
        
        Args:
            query: Search query text
            workspace_id: Workspace to search in
            limit: Maximum results to return
            document_ids: Optional list of document IDs to filter
            semantic_weight: Weight for semantic scores (0-1)
            keyword_weight: Weight for keyword scores (0-1)
            db: Database session
            
        Returns:
            SearchResponse with fused results
        """
        import time
        start_time = time.perf_counter()
        
        # Native keyword retrieval is the default; Ollama-backed vectors are optional.
        if not self.config.enable_semantic:
            keyword_response = await self.keyword_search(
                query=query,
                workspace_id=workspace_id,
                limit=min(limit, self.config.max_limit),
                document_ids=document_ids,
            )
            for rank, result in enumerate(keyword_response.results, 1):
                result.rank = rank
                result.search_type = "keyword"
            return SearchResponse(
                results=keyword_response.results,
                total_found=keyword_response.total_found,
                query=query,
                search_type="keyword",
                latency_ms=keyword_response.latency_ms,
            )

        # Get more results for fusion
        fetch_limit = min(limit * 3, self.config.rerank_top_k)
        
        # Keep keyword retrieval useful when the optional embedding service is down.
        semantic_task = self.semantic_search(
            query=query,
            workspace_id=workspace_id,
            limit=fetch_limit,
            document_ids=document_ids,
            similarity_threshold=similarity_threshold,
        )
        semantic_response, keyword_response = await asyncio.gather(
            semantic_task,
            self.keyword_search(
                query=query,
                workspace_id=workspace_id,
                limit=fetch_limit,
                document_ids=document_ids,
            ),
            return_exceptions=True,
        )

        if isinstance(semantic_response, BaseException):
            if isinstance(semantic_response, asyncio.CancelledError):
                raise semantic_response
            logger.warning("semantic_search_unavailable_using_keyword: %s", semantic_response)
            semantic_response = None
        if isinstance(keyword_response, BaseException):
            if isinstance(keyword_response, asyncio.CancelledError):
                raise keyword_response
            logger.warning("keyword_search_unavailable: %s", keyword_response)
            keyword_response = None
        if semantic_response is None and keyword_response is None:
            raise RuntimeError("Both semantic and keyword search failed")
        
        # Fuse results using RRF
        fused_results = self._reciprocal_rank_fusion(
            semantic_response.results if semantic_response else [],
            keyword_response.results if keyword_response else [],
            k=60,  # RRF parameter
        )
        actual_search_type = (
            "hybrid"
            if semantic_response is not None and keyword_response is not None
            else "semantic"
            if semantic_response is not None
            else "keyword"
        )
        
        # Apply limit
        fused_results = fused_results[:limit]
        
        # Update ranks
        for rank, result in enumerate(fused_results, 1):
            result.rank = rank
            result.search_type = actual_search_type
        
        total_latency = (time.perf_counter() - start_time) * 1000
        
        return SearchResponse(
            results=fused_results,
            total_found=len(fused_results),
            query=query,
            search_type=actual_search_type,
            latency_ms=total_latency,
            embedding_latency_ms=(
                semantic_response.embedding_latency_ms if semantic_response else 0.0
            ),
        )
    
    def _reciprocal_rank_fusion(
        self,
        semantic_results: list[SearchResult],
        keyword_results: list[SearchResult],
        k: int = 60,
    ) -> list[SearchResult]:
        """
        Combine results using Reciprocal Rank Fusion (RRF).

        RRF score = sum(1 / (k + rank)) across each ranked list.
        This is rank-based so raw score scales don't matter: no normalization needed.
        k=60 is the standard constant that dampens the effect of high ranks.
        """
        # Map chunk_id -> (best result object, 1-based rank in that list)
        sem_map: dict = {r.chunk.id: (r, i + 1) for i, r in enumerate(semantic_results)}
        kw_map:  dict = {r.chunk.id: (r, i + 1) for i, r in enumerate(keyword_results)}

        all_ids = set(sem_map.keys()) | set(kw_map.keys())

        scored: list[SearchResult] = []
        for chunk_id in all_ids:
            rrf_score = 0.0
            result = None

            if chunk_id in sem_map:
                r, rank = sem_map[chunk_id]
                rrf_score += 1.0 / (k + rank)
                result = r

            if chunk_id in kw_map:
                r, rank = kw_map[chunk_id]
                rrf_score += 1.0 / (k + rank)
                if result is None:
                    result = r

            if result is not None:
                scored.append(SearchResult(
                    chunk=result.chunk,
                    document=result.document,
                    score=rrf_score,
                    search_type="hybrid",
                    rank=0,  # Set by caller after sorting
                ))

        scored.sort(key=lambda x: x.score, reverse=True)
        return scored
    
    async def search(
        self,
        query: str,
        workspace_id: UUID,
        search_type: str = "hybrid",
        limit: int = 10,
        document_ids: Optional[list[UUID]] = None,
        similarity_threshold: Optional[float] = None,
        **kwargs,
    ) -> SearchResponse:
        """
        Main search method with automatic type selection.
        
        Args:
            query: Search query
            workspace_id: Workspace ID
            search_type: "semantic", "keyword", or "hybrid"
            limit: Max results
            document_ids: Optional document filter
            similarity_threshold: Minimum cosine similarity (0-1)
            **kwargs: Additional parameters
            
        Returns:
            SearchResponse
        """
        if search_type == "semantic":
            if not self.config.enable_semantic:
                logger.info("semantic_search_disabled_using_native_keyword")
                return await self.keyword_search(
                    query=query,
                    workspace_id=workspace_id,
                    limit=limit,
                    document_ids=document_ids,
                )
            return await self.semantic_search(
                query, workspace_id, limit, document_ids,
                similarity_threshold=similarity_threshold,
            )
        elif search_type == "keyword":
            return await self.keyword_search(query, workspace_id, limit, document_ids)
        elif search_type == "hybrid":
            return await self.hybrid_search(
                query, workspace_id, limit, document_ids,
                similarity_threshold=similarity_threshold,
            )
        else:
            raise ValueError(f"Unknown search type: {search_type}")
    
    async def create_hnsw_index(self, db: Optional[AsyncSession] = None) -> bool:
        """
        Create HNSW index on chunk embeddings for faster search.
        
        Note: Requires pgvector 0.5.0+ and sufficient data for benefit.
        Only works with PostgreSQL.
        """
        if is_sqlite or not HAS_PGVECTOR:
            logger.info("hnsw_index_skipped_sqlite")
            return False
            
        async with get_db_context() as session:
            try:
                # Check if index already exists
                result = await session.execute(text("""
                    SELECT indexname FROM pg_indexes 
                    WHERE tablename = 'chunks' AND indexname = 'ix_chunks_embedding_hnsw'
                """))
                if result.scalar():
                    logger.info("hnsw_index_already_exists")
                    return True
                
                # Create HNSW index
                await session.execute(text(f"""
                    CREATE INDEX ix_chunks_embedding_hnsw 
                    ON chunks USING hnsw (embedding vector_cosine_ops)
                    WITH (m = {self.config.hnsw_m}, ef_construction = {self.config.hnsw_ef_construction})
                """))
                await session.commit()
                
                logger.info(
                    "hnsw_index_created",
                    m=self.config.hnsw_m,
                    ef_construction=self.config.hnsw_ef_construction,
                )
                return True
                
            except Exception as e:
                logger.error("hnsw_index_creation_failed error=%s", str(e))
                await session.rollback()
                return False
    
    async def set_hnsw_ef_search(self, ef_search: Optional[int] = None, db: Optional[AsyncSession] = None):
        """Set ef_search parameter for HNSW index (session-level). PostgreSQL only."""
        if is_sqlite or not HAS_PGVECTOR:
            return
            
        ef = ef_search or self.config.hnsw_ef_search
        async with get_db_context() as session:
            await session.execute(text(f"SET hnsw.ef_search = {ef}"))
    
    async def get_index_stats(self, db: Optional[AsyncSession] = None) -> dict:
        """Get statistics about the vector index."""
        async with get_db_context() as session:
            # Total chunks with embeddings
            total_result = await session.execute(
                select(func.count(Chunk.id)).where(Chunk.embedding.is_not(None))
            )
            total_with_embeddings = total_result.scalar()
            
            # Total chunks
            all_result = await session.execute(select(func.count(Chunk.id)))
            total_chunks = all_result.scalar()
            
            return {
                "total_chunks": total_chunks,
                "chunks_with_embeddings": total_with_embeddings,
                "embedding_coverage": total_with_embeddings / total_chunks if total_chunks > 0 else 0,
                "embedding_dimensions": self.embedding_service.dimensions,
                "backend": "sqlite" if is_sqlite else ("pgvector" if HAS_PGVECTOR else "none"),
            }


# Singleton instance
_vector_search_service: Optional[VectorSearchService] = None


def get_vector_search_service(
    config: Optional[SearchConfig] = None,
    embedding_service: Optional[EmbeddingService] = None,
) -> VectorSearchService:
    """Get or create the global vector search service instance."""
    global _vector_search_service
    if _vector_search_service is None:
        _vector_search_service = VectorSearchService(config, embedding_service)
    return _vector_search_service

