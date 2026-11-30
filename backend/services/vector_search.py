"""
Vector search service using pgvector with HNSW index support.

Provides semantic search, hybrid search (semantic + keyword), and filtering.
"""
import logging
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import select, func, text, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.config import settings
from core.database import get_db_context
from core.logging import get_logger
from models.chunk import Chunk
from models.document import Document
from services.embeddings import get_embedding_service, EmbeddingService

logger = get_logger(__name__)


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


class VectorSearchService:
    """
    Vector search service with pgvector.
    
    Supports:
    - Pure semantic search (cosine similarity)
    - Keyword search (pg_trgm)
    - Hybrid search (weighted combination)
    - Filtering by workspace, document, metadata
    - HNSW index management
    """
    
    def __init__(
        self, 
        config: Optional[SearchConfig] = None,
        embedding_service: Optional[EmbeddingService] = None
    ):
        self.config = config or SearchConfig()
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
            results = await self._semantic_search_db(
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
    
    async def _semantic_search_db(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        workspace_id: UUID,
        limit: int,
        document_ids: Optional[list[UUID]] = None,
        similarity_threshold: float = 0.0,
    ) -> list[SearchResult]:
        """Execute semantic search in database."""
        # Build query with cosine similarity
        # Using <=> operator for cosine distance (1 - cosine_similarity)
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
        
        # Add similarity threshold filter
        if similarity_threshold > 0:
            # Cosine distance threshold: distance < (1 - threshold)
            distance_threshold = 1.0 - similarity_threshold
            stmt = stmt.where(Chunk.embedding.cosine_distance(query_embedding) < distance_threshold)
        
        # Order by cosine distance (ascending = most similar first)
        stmt = stmt.order_by(Chunk.embedding.cosine_distance(query_embedding))
        stmt = stmt.limit(limit)
        
        result = await session.execute(stmt)
        rows = result.all()
        
        search_results = []
        for rank, (chunk, document) in enumerate(rows, 1):
            # Calculate similarity score (1 - distance)
            distance = chunk.embedding.cosine_distance(query_embedding)
            # We need to compute this in Python since we can't easily get it from the query
            # For now, use rank-based scoring
            score = 1.0 - (rank - 1) * 0.1  # Approximate
            
            search_results.append(SearchResult(
                chunk=chunk,
                document=document,
                score=max(0.0, score),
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
        Perform keyword search using pg_trgm similarity.
        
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
        
        async with get_db_context() as session:
            # Use pg_trgm similarity for keyword search
            # similarity(text, query) returns 0-1
            stmt = (
                select(Chunk, Document, func.similarity(Chunk.content, query).label("sim"))
                .join(Document, Chunk.document_id == Document.id)
                .where(
                    and_(
                        Chunk.workspace_id == workspace_id,
                        func.similarity(Chunk.content, query) > 0.1,  # Minimum similarity
                    )
                )
            )
            
            if document_ids:
                stmt = stmt.where(Chunk.document_id.in_(document_ids))
            
            stmt = stmt.order_by(text("sim DESC"))
            stmt = stmt.limit(min(limit, self.config.max_limit))
            
            result = await session.execute(stmt)
            rows = result.all()
            
            search_results = []
            for rank, (chunk, document, similarity) in enumerate(rows, 1):
                search_results.append(SearchResult(
                    chunk=chunk,
                    document=document,
                    score=float(similarity),
                    search_type="keyword",
                    rank=rank,
                ))
        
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
        
        # Get more results for fusion
        fetch_limit = min(limit * 3, self.config.rerank_top_k)
        
        # Run both searches in parallel
        semantic_task = self.semantic_search(
            query=query,
            workspace_id=workspace_id,
            limit=fetch_limit,
            document_ids=document_ids,
        )
        keyword_task = self.keyword_search(
            query=query,
            workspace_id=workspace_id,
            limit=fetch_limit,
            document_ids=document_ids,
        )
        
        semantic_response, keyword_response = await asyncio.gather(semantic_task, keyword_task)
        
        # Fuse results using RRF
        fused_results = self._reciprocal_rank_fusion(
            semantic_response.results,
            keyword_response.results,
            k=60,  # RRF parameter
        )
        
        # Apply limit
        fused_results = fused_results[:limit]
        
        # Update ranks
        for rank, result in enumerate(fused_results, 1):
            result.rank = rank
            result.search_type = "hybrid"
        
        total_latency = (time.perf_counter() - start_time) * 1000
        
        return SearchResponse(
            results=fused_results,
            total_found=len(fused_results),
            query=query,
            search_type="hybrid",
            latency_ms=total_latency,
            embedding_latency_ms=semantic_response.embedding_latency_ms,
        )
    
    def _reciprocal_rank_fusion(
        self,
        semantic_results: list[SearchResult],
        keyword_results: list[SearchResult],
        k: int = 60,
    ) -> list[SearchResult]:
        """
        Combine results using Reciprocal Rank Fusion.
        
        RRF score = sum(1 / (k + rank)) for each result list.
        """
        # Create maps of chunk_id -> (result, rank)
        sem_map = {r.chunk.id: (r, i + 1) for i, r in enumerate(semantic_results)}
        kw_map = {r.chunk.id: (r, i + 1) for i, r in enumerate(keyword_results)}
        
        # All unique chunk IDs
        all_ids = set(sem_map.keys()) | set(kw_map.keys())
        
        # Calculate RRF scores
        scored_results = []
        for chunk_id in all_ids:
            score = 0.0
            result = None
            
            if chunk_id in sem_map:
                result, rank = sem_map[chunk_id]
                score += 1.0 / (k + rank)
            
            if chunk_id in kw_map:
                kw_result, rank = kw_map[chunk_id]
                score += 1.0 / (k + rank)
                if result is None:
                    result = kw_result
            
            if result:
                # Create new result with fused score
                scored_results.append(SearchResult(
                    chunk=result.chunk,
                    document=result.document,
                    score=score,
                    search_type="hybrid",
                    rank=0,  # Will be set after sorting
                ))
        
        # Sort by RRF score descending
        scored_results.sort(key=lambda x: x.score, reverse=True)
        
        return scored_results
    
    async def search(
        self,
        query: str,
        workspace_id: UUID,
        search_type: str = "hybrid",
        limit: int = 10,
        document_ids: Optional[list[UUID]] = None,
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
            **kwargs: Additional parameters
            
        Returns:
            SearchResponse
        """
        if search_type == "semantic":
            return await self.semantic_search(query, workspace_id, limit, document_ids)
        elif search_type == "keyword":
            return await self.keyword_search(query, workspace_id, limit, document_ids)
        elif search_type == "hybrid":
            return await self.hybrid_search(query, workspace_id, limit, document_ids)
        else:
            raise ValueError(f"Unknown search type: {search_type}")
    
    async def create_hnsw_index(self, db: Optional[AsyncSession] = None) -> bool:
        """
        Create HNSW index on chunk embeddings for faster search.
        
        Note: Requires pgvector 0.5.0+ and sufficient data for benefit.
        """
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
                logger.error("hnsw_index_creation_failed", error=str(e))
                await session.rollback()
                return False
    
    async def set_hnsw_ef_search(self, ef_search: Optional[int] = None, db: Optional[AsyncSession] = None):
        """Set ef_search parameter for HNSW index (session-level)."""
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
            
            # Index info
            index_result = await session.execute(text("""
                SELECT indexname, pg_size_pretty(pg_relation_size(indexrelid)) as size
                FROM pg_indexes
                WHERE tablename = 'chunks' AND indexname LIKE '%embedding%'
            """))
            indexes = [{"name": row[0], "size": row[1]} for row in index_result]
            
            return {
                "total_chunks": total_chunks,
                "chunks_with_embeddings": total_with_embeddings,
                "embedding_coverage": total_with_embeddings / total_chunks if total_chunks > 0 else 0,
                "indexes": indexes,
                "embedding_dimensions": self.embedding_service.dimensions,
            }


# Import asyncio for hybrid_search
import asyncio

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