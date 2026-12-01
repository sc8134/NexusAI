"""
Context retrieval service for RAG (Retrieval-Augmented Generation).

Combines vector search with LLM to provide context-aware responses.
"""
import asyncio
import time
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from core.config import settings
from core.logging import get_logger
from models.chunk import Chunk
from models.document import Document
from services.vector_search import get_vector_search_service, SearchResult, SearchResponse, SearchConfig
from ai.providers.ollama import get_llm_service, LLMService, LLMConfig, ChatMessage

logger = get_logger(__name__)


@dataclass
class RetrievalConfig:
    """Configuration for context retrieval."""
    # Search parameters
    search_type: str = "hybrid"  # semantic, keyword, hybrid
    max_context_chunks: int = 5
    similarity_threshold: float = 0.0
    max_context_tokens: int = 4000  # Reserve tokens for context
    
    # LLM parameters
    temperature: float = 0.7
    max_tokens: int = 2000
    system_prompt: Optional[str] = None


@dataclass
class ContextChunk:
    """A retrieved chunk with relevance info."""
    chunk: Chunk
    document: Document
    score: float
    rank: int


@dataclass
class RetrievalResult:
    """Result of context retrieval and generation."""
    answer: str
    context_chunks: list[ContextChunk]
    conversation_id: Optional[UUID]
    tokens_used: int
    retrieval_latency_ms: float
    generation_latency_ms: float
    total_latency_ms: float


class ContextRetriever:
    """
    Retrieves relevant context and generates responses using RAG.
    
    Pipeline:
    1. Search for relevant chunks (semantic/keyword/hybrid)
    2. Build context from top chunks
    3. Generate response with LLM using context
    """

    def __init__(
        self,
        vector_search=None,
        llm_service: Optional[LLMService] = None,
        config: Optional[RetrievalConfig] = None,
    ):
        self.vector_search = vector_search or get_vector_search_service()
        self.llm_service = llm_service or get_llm_service()
        self.config = config or RetrievalConfig()

    def _build_context(self, chunks: list[SearchResult], max_tokens: int) -> tuple[str, list[ContextChunk]]:
        """
        Build context string from search results, respecting token limit.
        
        Returns:
            Tuple of (context_string, context_chunks_used)
        """
        if not chunks:
            return "", []

        context_parts = []
        context_chunks = []
        current_tokens = 0

        for result in chunks:
            # Estimate tokens (rough: 1 token ≈ 4 chars)
            chunk_tokens = result.chunk.token_count or max(1, len(result.chunk.content) // 4)
            
            if current_tokens + chunk_tokens > max_tokens:
                # Try to fit a truncated version
                remaining = max_tokens - current_tokens
                if remaining > 100:  # Only add if meaningful space
                    truncated_content = result.chunk.content[:remaining * 4]
                    context_parts.append(
                        f"[Document: {result.document.original_filename}, "
                        f"Chunk {result.chunk.chunk_index}, Score: {result.score:.3f}]\n"
                        f"{truncated_content}...\n"
                    )
                    context_chunks.append(ContextChunk(
                        chunk=result.chunk,
                        document=result.document,
                        score=result.score,
                        rank=result.rank,
                    ))
                break

            context_parts.append(
                f"[Document: {result.document.original_filename}, "
                f"Chunk {result.chunk.chunk_index}, Score: {result.score:.3f}]\n"
                f"{result.chunk.content}\n"
            )
            context_chunks.append(ContextChunk(
                chunk=result.chunk,
                document=result.document,
                score=result.score,
                rank=result.rank,
            ))
            current_tokens += chunk_tokens

        context = "\n---\n".join(context_parts)
        return context, context_chunks

    def _build_messages(
        self,
        user_message: str,
        context: str,
        conversation_history: Optional[list[ChatMessage]] = None,
        system_prompt: Optional[str] = None,
    ) -> list[ChatMessage]:
        """Build message list for LLM."""
        messages = []

        # System prompt
        default_system = """You are NexusAI, a personal intelligence assistant. 
Answer questions using ONLY the provided context from the user's documents.
If the context doesn't contain the answer, say so clearly.
Cite sources by referencing document names and chunk numbers.
Be concise, accurate, and helpful."""
        
        messages.append(ChatMessage(role="system", content=system_prompt or default_system))

        # Add context if available
        if context:
            messages.append(ChatMessage(
                role="system",
                content=f"CONTEXT FROM USER'S DOCUMENTS:\n{context}\n\n---\nUse only this context to answer."
            ))

        # Add conversation history
        if conversation_history:
            for msg in conversation_history:
                messages.append(msg)

        # Add current user message
        messages.append(ChatMessage(role="user", content=user_message))

        return messages

    async def retrieve_and_generate(
        self,
        query: str,
        workspace_id: UUID,
        conversation_history: Optional[list[ChatMessage]] = None,
        document_ids: Optional[list[UUID]] = None,
        config: Optional[RetrievalConfig] = None,
    ) -> RetrievalResult:
        """
        Retrieve relevant context and generate response.
        
        Args:
            query: User's question
            workspace_id: Workspace to search in
            conversation_history: Previous messages for context
            document_ids: Optional filter to specific documents
            config: Optional retrieval config override
            
        Returns:
            RetrievalResult with answer and metadata
        """
        cfg = config or self.config
        total_start = time.perf_counter()

        # Step 1: Retrieve relevant chunks
        retrieval_start = time.perf_counter()
        search_response: SearchResponse = await self.vector_search.search(
            query=query,
            workspace_id=workspace_id,
            search_type=cfg.search_type,
            limit=cfg.max_context_chunks * 2,  # Fetch more for better selection
            document_ids=document_ids,
        )
        retrieval_latency = (time.perf_counter() - retrieval_start) * 1000

        # Step 2: Build context
        context, context_chunks = self._build_context(
            search_response.results,
            cfg.max_context_tokens,
        )

        # Step 3: Generate response
        generation_start = time.perf_counter()
        
        # Configure LLM
        llm_config = LLMConfig(
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
        )

        messages = self._build_messages(
            user_message=query,
            context=context,
            conversation_history=conversation_history,
            system_prompt=cfg.system_prompt,
        )

        llm_response = await self.llm_service.chat(messages, llm_config)
        generation_latency = (time.perf_counter() - generation_start) * 1000

        total_latency = (time.perf_counter() - total_start) * 1000

        logger.info(
            "rag_completed",
            workspace_id=str(workspace_id),
            query=query[:50],
            context_chunks=len(context_chunks),
            tokens_prompt=llm_response.tokens_prompt,
            tokens_completion=llm_response.tokens_completion,
            total_latency_ms=round(total_latency, 2),
        )

        return RetrievalResult(
            answer=llm_response.content,
            context_chunks=context_chunks,
            conversation_id=None,  # Set by caller
            tokens_used=llm_response.tokens_prompt + llm_response.tokens_completion,
            retrieval_latency_ms=retrieval_latency,
            generation_latency_ms=generation_latency,
            total_latency_ms=total_latency,
        )

    async def stream_retrieve_and_generate(
        self,
        query: str,
        workspace_id: UUID,
        conversation_history: Optional[list[ChatMessage]] = None,
        document_ids: Optional[list[UUID]] = None,
        config: Optional[RetrievalConfig] = None,
    ):
        """
        Retrieve context and stream response generation.
        
        Yields:
            StreamChunk objects with partial responses
        """
        cfg = config or self.config

        # Retrieve context (non-streaming)
        search_response: SearchResponse = await self.vector_search.search(
            query=query,
            workspace_id=workspace_id,
            search_type=cfg.search_type,
            limit=cfg.max_context_chunks * 2,
            document_ids=document_ids,
        )

        context, context_chunks = self._build_context(
            search_response.results,
            cfg.max_context_tokens,
        )

        # Configure LLM
        llm_config = LLMConfig(
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
        )

        messages = self._build_messages(
            user_message=query,
            context=context,
            conversation_history=conversation_history,
            system_prompt=cfg.system_prompt,
        )

        # Stream generation
        async for chunk in self.llm_service.stream_chat(messages, llm_config):
            yield chunk


# Singleton instance
_context_retriever: Optional[ContextRetriever] = None


def get_context_retriever(
    vector_search=None,
    llm_service: Optional[LLMService] = None,
    config: Optional[RetrievalConfig] = None,
) -> ContextRetriever:
    """Get or create the global context retriever instance."""
    global _context_retriever
    if _context_retriever is None:
        _context_retriever = ContextRetriever(vector_search, llm_service, config)
    return _context_retriever