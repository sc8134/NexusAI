"""
Ollama LLM provider for local chat models.

Supports Qwen, Llama, DeepSeek, Phi, Mistral and other Ollama-compatible models.
Fully local - no external API dependencies.
"""
import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import AsyncGenerator, Optional

import ollama

from core.config import settings
from core.exceptions import ExternalServiceError
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class LLMConfig:
    """Configuration for LLM generation."""
    model: str = "qwen3:8b"
    base_url: str = "http://localhost:11434"
    timeout: float = 120.0
    temperature: float = 0.7
    max_tokens: int = 4096
    top_p: float = 0.9
    top_k: int = 40
    repeat_penalty: float = 1.1
    num_ctx: int = 8192
    num_predict: int = -1  # -1 = no limit


@dataclass
class ChatMessage:
    """Chat message for LLM conversation."""
    role: str  # "system", "user", "assistant"
    content: str


@dataclass
class LLMResponse:
    """Result of LLM generation."""
    content: str
    model: str
    provider: str
    tokens_prompt: int
    tokens_completion: int
    latency_ms: float
    finish_reason: str = "stop"


@dataclass
class StreamChunk:
    """Single chunk from streaming response."""
    content: str
    done: bool
    tokens_prompt: int = 0
    tokens_completion: int = 0


class LLMProvider(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> LLMResponse:
        pass

    @abstractmethod
    async def stream_chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        pass

    @abstractmethod
    async def health_check(self) -> dict:
        pass

    @property
    @abstractmethod
    def model_name(self) -> str:
        pass

    @property
    @abstractmethod
    def provider_name(self) -> str:
        pass


class OllamaLLMProvider(LLMProvider):
    """Ollama local LLM provider for chat models."""

    # Common Ollama chat models and their characteristics
    RECOMMENDED_MODELS = {
        "qwen3:8b": {"context": 32768, "size": "4.7GB", "description": "Qwen 3 8B - Best overall quality"},
        "qwen3:4b": {"context": 32768, "size": "2.5GB", "description": "Qwen 3 4B - Fast and efficient"},
        "llama3.1:8b": {"context": 131072, "size": "4.7GB", "description": "Llama 3.1 8B - Strong reasoning"},
        "llama3.1:70b": {"context": 131072, "size": "40GB", "description": "Llama 3.1 70B - Maximum quality"},
        "deepseek-r1:8b": {"context": 131072, "size": "4.9GB", "description": "DeepSeek R1 8B - Reasoning model"},
        "deepseek-r1:14b": {"context": 131072, "size": "9GB", "description": "DeepSeek R1 14B - Better reasoning"},
        "phi3:mini": {"context": 128000, "size": "2.3GB", "description": "Phi 3 Mini - Very fast"},
        "phi3:medium": {"context": 128000, "size": "7.9GB", "description": "Phi 3 Medium - Balanced"},
        "mistral:7b": {"context": 32768, "size": "4.1GB", "description": "Mistral 7B - Good general purpose"},
        "gemma2:9b": {"context": 8192, "size": "5.4GB", "description": "Gemma 2 9B - Google's model"},
    }

    def __init__(self, config: LLMConfig):
        self.config = config
        self._client: Optional[ollama.AsyncClient] = None
        self._model_info: Optional[dict] = None

    async def _get_client(self) -> ollama.AsyncClient:
        if self._client is None:
            self._client = ollama.AsyncClient(
                host=self.config.base_url,
                timeout=self.config.timeout,
            )
        return self._client

    async def _ensure_model(self) -> None:
        """Pull model if not already available."""
        client = await self._get_client()
        try:
            await client.show(self.config.model)
        except ollama.ResponseError:
            logger.info("pulling_ollama_model model=%s", self.config.model)
            await client.pull(self.config.model)

    @property
    def model_name(self) -> str:
        return self.config.model

    @property
    def provider_name(self) -> str:
        return "ollama"

    def _build_options(self, config: Optional[LLMConfig] = None) -> dict:
        """Build Ollama options from config."""
        cfg = config or self.config
        return {
            "temperature": cfg.temperature,
            "num_predict": cfg.max_tokens if cfg.max_tokens > 0 else -1,
            "top_p": cfg.top_p,
            "top_k": cfg.top_k,
            "repeat_penalty": cfg.repeat_penalty,
            "num_ctx": cfg.num_ctx,
        }

    def _convert_messages(self, messages: list[ChatMessage]) -> list[dict]:
        """Convert ChatMessage list to Ollama format."""
        return [{"role": msg.role, "content": msg.content} for msg in messages]

    async def chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> LLMResponse:
        """Generate a complete chat response."""
        await self._ensure_model()
        client = await self._get_client()

        start_time = time.perf_counter()
        options = self._build_options(config)

        try:
            response = await client.chat(
                model=self.config.model,
                messages=self._convert_messages(messages),
                options=options,
                stream=False,
            )

            latency_ms = (time.perf_counter() - start_time) * 1000

            # Extract token counts
            prompt_tokens = response.get("prompt_eval_count", 0)
            completion_tokens = response.get("eval_count", 0)

            logger.info(
                "ollama_chat_completed",
                model=self.config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=round(latency_ms, 2),
            )

            return LLMResponse(
                content=response["message"]["content"],
                model=self.config.model,
                provider=self.provider_name,
                tokens_prompt=prompt_tokens,
                tokens_completion=completion_tokens,
                latency_ms=latency_ms,
                finish_reason=response.get("done_reason", "stop"),
            )

        except Exception as exc:
            logger.error("ollama_chat_failed model=%s error=%s", self.config.model, str(exc))
            raise ExternalServiceError(
                service="ollama",
                message=f"Chat generation failed: {exc}",
            )

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Stream chat response token by token."""
        await self._ensure_model()
        client = await self._get_client()

        options = self._build_options(config)

        try:
            stream = await client.chat(
                model=self.config.model,
                messages=self._convert_messages(messages),
                options=options,
                stream=True,
            )

            async for chunk in stream:
                content = chunk.get("message", {}).get("content", "")
                done = chunk.get("done", False)

                prompt_tokens = chunk.get("prompt_eval_count", 0)
                completion_tokens = chunk.get("eval_count", 0)

                yield StreamChunk(
                    content=content,
                    done=done,
                    tokens_prompt=prompt_tokens,
                    tokens_completion=completion_tokens,
                )

        except Exception as exc:
            logger.error("ollama_stream_chat_failed model=%s error=%s", self.config.model, str(exc))
            raise ExternalServiceError(
                service="ollama",
                message=f"Stream chat failed: {exc}",
            )

    async def health_check(self) -> dict:
        """Check Ollama provider health."""
        result = {"provider": self.provider_name, "model": self.model_name, "healthy": False}
        try:
            client = await self._get_client()
            await client.show(self.config.model)
            result["healthy"] = True
        except Exception as exc:
            result["error"] = str(exc)
        return result


class LLMService:
    """
    Ollama-only LLM service for chat completions.

    Fully local - no external API calls.
    Supports Qwen, Llama, DeepSeek, Phi, Mistral, Gemma models.
    """

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or self._default_config()
        self._provider = OllamaLLMProvider(self.config)

        logger.info(
            "llm_service_initialized",
            provider=self._provider.provider_name,
            model=self._provider.model_name,
        )

    def _default_config(self) -> LLMConfig:
        return LLMConfig(
            model="qwen3:8b",
            base_url=settings.OLLAMA_BASE_URL,
        )

    @property
    def model_name(self) -> str:
        return self._provider.model_name

    @property
    def provider_name(self) -> str:
        return self._provider.provider_name

    async def chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> LLMResponse:
        """Generate a chat completion."""
        try:
            return await self._provider.chat(messages, config)
        except Exception as exc:
            logger.error(
                "llm_chat_failed",
                provider=self.provider_name,
                error=str(exc),
            )
            raise ExternalServiceError(
                service="ollama",
                message=f"Chat generation failed: {exc}",
            )

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        config: Optional[LLMConfig] = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        """Stream a chat completion."""
        try:
            async for chunk in self._provider.stream_chat(messages, config):
                yield chunk
        except Exception as exc:
            logger.error(
                "llm_stream_chat_failed",
                provider=self.provider_name,
                error=str(exc),
            )
            raise ExternalServiceError(
                service="ollama",
                message=f"Stream chat failed: {exc}",
            )

    async def health_check(self) -> dict:
        """Check LLM provider health."""
        return await self._provider.health_check()

    def set_model(self, model: str):
        """Change the model."""
        self.config.model = model
        self._provider.config.model = model
        self._provider._model_info = None
        logger.info("llm_model_changed model=%s", model)


# Singleton instance
_llm_service: Optional[LLMService] = None


def get_llm_service(config: Optional[LLMConfig] = None) -> LLMService:
    """Get or create the global LLM service instance."""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService(config)
    return _llm_service
