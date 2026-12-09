"""
Embedding generation service using Ollama (local, only provider).

Uses nomic-embed-text by default (768 dimensions): fully local, no external APIs.
"""
import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import ollama

from core.config import settings
from core.exceptions import ExternalServiceError
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class EmbeddingConfig:
    """Configuration for embedding generation."""
    ollama_model: str = "nomic-embed-text"  # 768 dimensions
    ollama_base_url: str = "http://localhost:11434"
    ollama_timeout: float = 30.0

    # General settings
    batch_size: int = 32
    max_retries: int = 3
    retry_delay: float = 1.0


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
        pass

    @abstractmethod
    async def embed_single(self, text: str) -> list[float]:
        pass

    @property
    @abstractmethod
    def dimensions(self) -> int:
        pass

    @property
    @abstractmethod
    def model_name(self) -> str:
        pass

    @property
    @abstractmethod
    def provider_name(self) -> str:
        pass


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Ollama local embedding provider."""

    # Known dimensions for common Ollama embedding models
    _MODEL_DIMS: dict[str, int] = {
        "nomic-embed-text": 768,
        "nomic-embed-text-v1.5": 768,
        "mxbai-embed-large": 1024,
        "all-minilm": 384,
        "bge-m3": 1024,
        "snowflake-arctic-embed": 1024,
    }

    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self._client: Optional[ollama.AsyncClient] = None
        self._dimensions_cache: Optional[int] = None
        self._probed = False

    async def _get_client(self) -> ollama.AsyncClient:
        if self._client is None:
            self._client = ollama.AsyncClient(
                host=self.config.ollama_base_url,
                timeout=self.config.ollama_timeout,
            )
        return self._client

    async def _ensure_model(self) -> None:
        """Pull model if not already available."""
        client = await self._get_client()
        try:
            await client.show(self.config.ollama_model)
        except ollama.ResponseError:
            logger.info("pulling_ollama_model model=%s", self.config.ollama_model)
            await client.pull(self.config.ollama_model)

    @property
    def dimensions(self) -> int:
        if self._dimensions_cache is None:
            self._dimensions_cache = self._MODEL_DIMS.get(self.config.ollama_model, 768)
        return self._dimensions_cache

    async def _probe_dimensions(self) -> int:
        """Measure the real dimension from one embed call; cache it.

        The static map is only a pre-probe default: if the configured model
        is unknown, the map guesses 768, which would mismatch the stored
        vectors. The first real batch settles it.
        """
        if not self._probed:
            try:
                client = await self._get_client()
                response = await client.embed(
                    model=self.config.ollama_model,
                    input=["dimension probe"],
                )
                if response.embeddings:
                    self._dimensions_cache = len(response.embeddings[0])
            except Exception as exc:
                logger.warning("dimension_probe_failed using=%s error=%s",
                               self._dimensions_cache, exc)
            finally:
                self._probed = True
        return self._dimensions_cache or 768

    @property
    def model_name(self) -> str:
        return self.config.ollama_model

    @property
    def provider_name(self) -> str:
        return "ollama"

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Generate embeddings for a list of texts."""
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
        measured_dimensions = await self._probe_dimensions()

        start_time = time.perf_counter()
        all_embeddings: list[list[float]] = []
        total_tokens = 0

        for i in range(0, len(texts), self.config.batch_size):
            batch = texts[i : i + self.config.batch_size]
            batch_embeddings = await self._embed_batch(client, batch)
            all_embeddings.extend(batch_embeddings)
            total_tokens += sum(len(t.split()) for t in batch)

        latency_ms = (time.perf_counter() - start_time) * 1000

        logger.info("ollama_embeddings_generated count=%s model=%s latency_ms=%s", len(texts), self.model_name, round(latency_ms, 2))

        return EmbeddingResult(
            embeddings=all_embeddings,
            model=self.model_name,
            provider=self.provider_name,
            token_count=total_tokens,
            latency_ms=latency_ms,
            dimensions=measured_dimensions,
        )

    async def _embed_batch(
        self, client: ollama.AsyncClient, texts: list[str]
    ) -> list[list[float]]:
        """Embed a batch with retry logic."""
        last_error: Optional[Exception] = None

        for attempt in range(self.config.max_retries):
            try:
                response = await client.embed(
                    model=self.config.ollama_model,
                    input=texts,
                )
                return response.embeddings
            except Exception as exc:
                last_error = exc
                logger.warning("ollama_embed_retry attempt=%s/%s error=%s", attempt + 1, self.config.max_retries, exc)
                if attempt < self.config.max_retries - 1:
                    await asyncio.sleep(self.config.retry_delay * (attempt + 1))

        raise ExternalServiceError(
            service="ollama",
            message=(
                f"Failed to generate embeddings after {self.config.max_retries} "
                f"attempts: {last_error}"
            ),
        )

    async def embed_single(self, text: str) -> list[float]:
        result = await self.embed([text])
        return result.embeddings[0] if result.embeddings else []


class EmbeddingService:
    """
    Ollama-only embedding service.

    Uses nomic-embed-text (768 dimensions) by default.
    Fully local: no external API calls.
    """

    def __init__(self, config: Optional[EmbeddingConfig] = None):
        self.config = config or self._default_config()
        self._provider = OllamaEmbeddingProvider(self.config)

        logger.info("embedding_service_initialized provider=%s model=%s dims=%s", self._provider.provider_name, self._provider.model_name, self._provider.dimensions)

    def _default_config(self) -> EmbeddingConfig:
        return EmbeddingConfig(
            ollama_model="nomic-embed-text",
            ollama_base_url=settings.OLLAMA_BASE_URL,
        )

    @property
    def dimensions(self) -> int:
        return self._provider.dimensions

    @property
    def model_name(self) -> str:
        return self._provider.model_name

    @property
    def provider_name(self) -> str:
        return self._provider.provider_name

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        """Generate embeddings for a list of texts."""
        if not texts:
            return EmbeddingResult(
                embeddings=[],
                model=self.model_name,
                provider=self.provider_name,
                token_count=0,
                latency_ms=0,
                dimensions=self.dimensions,
            )

        try:
            return await self._provider.embed(texts)
        except Exception as exc:
            logger.error(
                "embedding_failed",
                provider=self.provider_name,
                error=str(exc),
            )
            raise ExternalServiceError(
                service="ollama",
                message=f"Embedding failed: {exc}",
            )

    async def embed_single(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        result = await self.embed([text])
        return result.embeddings[0] if result.embeddings else []

    async def embed_query(self, query: str) -> list[float]:
        """Generate embedding for a search query."""
        return await self.embed_single(query)

    async def health_check(self) -> dict:
        """Check Ollama provider health."""
        result: dict = {"provider": self.provider_name, "model": self.model_name, "healthy": False}
        try:
            await self._provider.embed_single("health check")
            result["healthy"] = True
        except Exception as exc:
            result["error"] = str(exc)
        return result


# Singleton instance
_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service(config: Optional[EmbeddingConfig] = None) -> EmbeddingService:
    """Get or create the global embedding service instance."""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService(config)
    return _embedding_service

