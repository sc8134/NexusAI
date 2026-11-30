"""
Embedding generation service supporting Ollama (primary) and OpenAI (fallback).
"""
import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from functools import lru_cache

import httpx
import ollama
from openai import AsyncOpenAI

from core.config import settings
from core.exceptions import ExternalServiceError
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class EmbeddingConfig:
    """Configuration for embedding generation."""
    # Ollama settings
    ollama_model: str = "nomic-embed-text"  # 768 dimensions
    ollama_base_url: str = "http://localhost:11434"
    ollama_timeout: float = 30.0
    
    # OpenAI settings (fallback)
    openai_model: str = "text-embedding-3-small"  # 1536 dimensions
    openai_api_key: Optional[str] = None
    openai_timeout: float = 30.0
    openai_dimensions: int = 1536
    
    # General settings
    batch_size: int = 32
    max_retries: int = 3
    retry_delay: float = 1.0
    
    # Provider selection
    primary_provider: str = "ollama"  # "ollama" or "openai"
    fallback_enabled: bool = True


@dataclass
class EmbeddingResult:
    """Result of embedding generation."""
    embeddings: list[list[float]]
    model: str
    provider: str
    token_count: int
    latency_ms: float
    dimensions: int


class EmbeddingProvider(ABC):
    """Abstract base class for embedding providers."""
    
    @abstractmethod
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Generate embeddings for texts."""
        pass
    
    @abstractmethod
    async def embed_single(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        pass
    
    @property
    @abstractmethod
    def dimensions(self) -> int:
        """Embedding dimensions."""
        pass
    
    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model name."""
        pass
    
    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Provider name."""
        pass


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Ollama local embedding provider."""
    
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self._client: Optional[ollama.AsyncClient] = None
        self._dimensions_cache: Optional[int] = None
    
    async def _get_client(self) -> ollama.AsyncClient:
        """Get or create Ollama async client."""
        if self._client is None:
            self._client = ollama.AsyncClient(
                host=self.config.ollama_base_url,
                timeout=self.config.ollama_timeout,
            )
        return self._client
    
    async def _ensure_model(self) -> None:
        """Ensure the model is available, pull if needed."""
        client = await self._get_client()
        try:
            await client.show(self.config.ollama_model)
        except ollama.ResponseError:
            logger.info("pulling_ollama_model", model=self.config.ollama_model)
            await client.pull(self.config.ollama_model)
    
    @property
    def dimensions(self) -> int:
        if self._dimensions_cache is None:
            # Default dimensions for known models
            model_dims = {
                "nomic-embed-text": 768,
                "nomic-embed-text-v1.5": 768,
                "mxbai-embed-large": 1024,
                "all-minilm": 384,
                "bge-m3": 1024,
                "snowflake-arctic-embed": 1024,
            }
            self._dimensions_cache = model_dims.get(self.config.ollama_model, 768)
        return self._dimensions_cache
    
    @property
    def model_name(self) -> str:
        return self.config.ollama_model
    
    @property
    def provider_name(self) -> str:
        return "ollama"
    
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Generate embeddings for multiple texts."""
        if not texts:
            return EmbeddingResult(
                embeddings=[],
                model=self.model_name,
                provider=self.provider_name,
                token_count=0,
                latency_ms=0,
                dimensions=self.dimensions,
            )
        
        await self._ensure_model()
        client = await self._get_client()
        
        start_time = time.perf_counter()
        embeddings = []
        total_tokens = 0
        
        # Process in batches
        for i in range(0, len(texts), self.config.batch_size):
            batch = texts[i:i + self.config.batch_size]
            batch_embeddings = await self._embed_batch(client, batch)
            embeddings.extend(batch_embeddings)
            # Estimate tokens (rough approximation)
            total_tokens += sum(len(t.split()) for t in batch)
        
        latency_ms = (time.perf_counter() - start_time) * 1000
        
        logger.info(
            "ollama_embeddings_generated",
            count=len(texts),
            model=self.model_name,
            latency_ms=latency_ms,
        )
        
        return EmbeddingResult(
            embeddings=embeddings,
            model=self.model_name,
            provider=self.provider_name,
            token_count=total_tokens,
            latency_ms=latency_ms,
            dimensions=self.dimensions,
        )
    
    async def _embed_batch(self, client: ollama.AsyncClient, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts with retries."""
        last_error = None
        
        for attempt in range(self.config.max_retries):
            try:
                # Ollama embed endpoint supports batch input
                response = await client.embed(
                    model=self.config.ollama_model,
                    input=texts,
                )
                return response.embeddings
            except Exception as e:
                last_error = e
                logger.warning(
                    "ollama_embed_retry",
                    attempt=attempt + 1,
                    max_retries=self.config.max_retries,
                    error=str(e),
                )
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(self.config.retry_delay * (attempt + 1))
        
        raise ExternalServiceError(
            service="ollama",
            message=f"Failed to generate embeddings after {self.config.max_retries} attempts: {last_error}",
        )
    
    async def embed_single(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        result = await self.embed([text])
        return result.embeddings[0] if result.embeddings else []


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """OpenAI embedding provider (fallback)."""
    
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self._client: Optional[AsyncOpenAI] = None
    
    async def _get_client(self) -> AsyncOpenAI:
        """Get or create OpenAI async client."""
        if self._client is None:
            if not self.config.openai_api_key:
                raise ExternalServiceError(
                    service="openai",
                    message="OpenAI API key not configured",
                )
            self._client = AsyncOpenAI(
                api_key=self.config.openai_api_key,
                timeout=self.config.openai_timeout,
            )
        return self._client
    
    @property
    def dimensions(self) -> int:
        return self.config.openai_dimensions
    
    @property
    def model_name(self) -> str:
        return self.config.openai_model
    
    @property
    def provider_name(self) -> str:
        return "openai"
    
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Generate embeddings for multiple texts."""
        if not texts:
            return EmbeddingResult(
                embeddings=[],
                model=self.model_name,
                provider=self.provider_name,
                token_count=0,
                latency_ms=0,
                dimensions=self.dimensions,
            )
        
        client = await self._get_client()
        
        start_time = time.perf_counter()
        embeddings = []
        total_tokens = 0
        
        # Process in batches
        for i in range(0, len(texts), self.config.batch_size):
            batch = texts[i:i + self.config.batch_size]
            batch_result = await self._embed_batch(client, batch)
            embeddings.extend(batch_result.embeddings)
            total_tokens += batch_result.token_count
        
        latency_ms = (time.perf_counter() - start_time) * 1000
        
        logger.info(
            "openai_embeddings_generated",
            count=len(texts),
            model=self.model_name,
            latency_ms=latency_ms,
        )
        
        return EmbeddingResult(
            embeddings=embeddings,
            model=self.model_name,
            provider=self.provider_name,
            token_count=total_tokens,
            latency_ms=latency_ms,
            dimensions=self.dimensions,
        )
    
    async def _embed_batch(self, client: AsyncOpenAI, texts: list[str]) -> EmbeddingResult:
        """Embed a batch of texts with retries."""
        last_error = None
        
        for attempt in range(self.config.max_retries):
            try:
                response = await client.embeddings.create(
                    model=self.config.openai_model,
                    input=texts,
                    dimensions=self.config.openai_dimensions if "3-" in self.config.openai_model else None,
                )
                embeddings = [item.embedding for item in response.data]
                return EmbeddingResult(
                    embeddings=embeddings,
                    model=self.model_name,
                    provider=self.provider_name,
                    token_count=response.usage.total_tokens,
                    latency_ms=0,  # Will be calculated by caller
                    dimensions=self.dimensions,
                )
            except Exception as e:
                last_error = e
                logger.warning(
                    "openai_embed_retry",
                    attempt=attempt + 1,
                    max_retries=self.config.max_retries,
                    error=str(e),
                )
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(self.config.retry_delay * (attempt + 1))
        
        raise ExternalServiceError(
            service="openai",
            message=f"Failed to generate embeddings after {self.config.max_retries} attempts: {last_error}",
        )
    
    async def embed_single(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        result = await self.embed([text])
        return result.embeddings[0] if result.embeddings else []


class EmbeddingService:
    """
    Main embedding service with primary provider and fallback.
    """
    
    def __init__(self, config: Optional[EmbeddingConfig] = None):
        self.config = config or self._default_config()
        self._primary: Optional[EmbeddingProvider] = None
        self._fallback: Optional[EmbeddingProvider] = None
        self._init_providers()
    
    def _default_config(self) -> EmbeddingConfig:
        """Create default configuration from settings."""
        return EmbeddingConfig(
            ollama_model="nomic-embed-text",
            ollama_base_url=settings.OLLAMA_BASE_URL,
            openai_api_key=settings.OPENAI_API_KEY,
            primary_provider="ollama",
            fallback_enabled=bool(settings.OPENAI_API_KEY),
        )
    
    def _init_providers(self):
        """Initialize primary and fallback providers."""
        if self.config.primary_provider == "ollama":
            self._primary = OllamaEmbeddingProvider(self.config)
            if self.config.fallback_enabled and self.config.openai_api_key:
                self._fallback = OpenAIEmbeddingProvider(self.config)
        elif self.config.primary_provider == "openai":
            self._primary = OpenAIEmbeddingProvider(self.config)
            if self.config.fallback_enabled:
                self._fallback = OllamaEmbeddingProvider(self.config)
        else:
            raise ValueError(f"Unknown primary provider: {self.config.primary_provider}")
        
        logger.info(
            "embedding_service_initialized",
            primary=self._primary.provider_name,
            primary_model=self._primary.model_name,
            primary_dims=self._primary.dimensions,
            fallback=self._fallback.provider_name if self._fallback else None,
        )
    
    @property
    def dimensions(self) -> int:
        """Get embedding dimensions of primary provider."""
        return self._primary.dimensions
    
    @property
    def model_name(self) -> str:
        """Get model name of primary provider."""
        return self._primary.model_name
    
    @property
    def provider_name(self) -> str:
        """Get provider name."""
        return self._primary.provider_name
    
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """
        Generate embeddings with automatic fallback.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            EmbeddingResult with embeddings and metadata
        """
        if not texts:
            return EmbeddingResult(
                embeddings=[],
                model=self.model_name,
                provider=self.provider_name,
                token_count=0,
                latency_ms=0,
                dimensions=self.dimensions,
            )
        
        # Try primary provider
        try:
            return await self._primary.embed(texts)
        except Exception as e:
            logger.warning(
                "primary_embedding_failed",
                provider=self._primary.provider_name,
                error=str(e),
            )
            
            # Try fallback if enabled
            if self._fallback and self.config.fallback_enabled:
                logger.info("trying_fallback_provider", provider=self._fallback.provider_name)
                try:
                    result = await self._fallback.embed(texts)
                    logger.info("fallback_embedding_succeeded", provider=self._fallback.provider_name)
                    return result
                except Exception as fallback_error:
                    logger.error(
                        "fallback_embedding_failed",
                        provider=self._fallback.provider_name,
                        error=str(fallback_error),
                    )
            
            # Both failed
            raise ExternalServiceError(
                service="embedding",
                message=f"All embedding providers failed. Primary: {e}",
            )
    
    async def embed_single(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        result = await self.embed([text])
        return result.embeddings[0] if result.embeddings else []
    
    async def embed_query(self, query: str) -> list[float]:
        """Generate embedding for a search query."""
        return await self.embed_single(query)
    
    async def health_check(self) -> dict:
        """Check health of embedding providers."""
        results = {
            "primary": {"provider": self._primary.provider_name, "healthy": False},
        }
        
        # Test primary
        try:
            await self._primary.embed_single("health check")
            results["primary"]["healthy"] = True
        except Exception as e:
            results["primary"]["error"] = str(e)
        
        # Test fallback
        if self._fallback:
            results["fallback"] = {"provider": self._fallback.provider_name, "healthy": False}
            try:
                await self._fallback.embed_single("health check")
                results["fallback"]["healthy"] = True
            except Exception as e:
                results["fallback"]["error"] = str(e)
        
        return results


# Singleton instance
_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service(config: Optional[EmbeddingConfig] = None) -> EmbeddingService:
    """Get or create the global embedding service instance."""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService(config)
    return _embedding_service