"""
AI module for NexusAI - Local LLM integration and RAG.
"""
from ai.providers.ollama import (
    LLMConfig,
    LLMService,
    ChatMessage,
    LLMResponse,
    StreamChunk,
    get_llm_service,
)

from ai.context_retrieval import (
    RetrievalConfig,
    ContextRetriever,
    RetrievalResult,
    ContextChunk,
    get_context_retriever,
)

__all__ = [
    # LLM Provider
    "LLMConfig",
    "LLMService",
    "ChatMessage",
    "LLMResponse",
    "StreamChunk",
    "get_llm_service",
    # Context Retrieval (RAG)
    "RetrievalConfig",
    "ContextRetriever",
    "RetrievalResult",
    "ContextChunk",
    "get_context_retriever",
]