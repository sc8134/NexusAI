"""
Core configuration for NexusAI backend.
Uses Pydantic Settings for type-safe configuration management.
"""
from functools import lru_cache
from typing import Optional, List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "NexusAI"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = Field(default="development", pattern="^(development|staging|production)$")
    DEBUG: bool = True
    API_PREFIX: str = "/api/v1"
    APP_MODE: str = Field(default="mock")  # 'mock' | 'real'
    USE_MOCK: bool = Field(default=True)

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    WORKERS: int = 1

    # Security
    SECRET_KEY: str = Field(default="", min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 8

    # Database
    DATABASE_URL: str = Field(default="sqlite+aiosqlite:///./nexus_ai.db")
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_POOL_TIMEOUT: int = 30

    # Redis
    REDIS_URL: str = Field(default="redis://localhost:6379/0")
    REDIS_MAX_CONNECTIONS: int = 50

    # CORS
    CORS_ORIGINS: List[str] = Field(default=["http://localhost:5173", "http://localhost:3000"])
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: List[str] = ["*"]
    CORS_ALLOW_HEADERS: List[str] = ["*"]

    # File Storage
    STORAGE_TYPE: str = Field(default="local", pattern="^(local|s3|r2)$")
    STORAGE_LOCAL_PATH: str = "./storage"
    STORAGE_MAX_FILE_SIZE: int = 50 * 1024 * 1024  # 50MB
    STORAGE_ALLOWED_TYPES: List[str] = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
        "text/markdown",
        "text/csv",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ]

    # Repository Processing
    REPO_MAX_FILE_SIZE: int = 1024 * 1024  # 1MB per file
    REPO_CLONE_TIMEOUT: int = 300  # 5 minutes
    REPO_ANALYSIS_BATCH_SIZE: int = 32
    REPO_SUPPORTED_LANGUAGES: List[str] = [
        "python", "javascript", "typescript", "go", "rust",
        "java", "cpp", "csharp", "ruby", "php", "swift",
        "kotlin", "scala",
    ]

    # AI Providers
    # Native keyword and graph intelligence works without Ollama.
    OPENAI_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_EMBEDDINGS_ENABLED: bool = False
    OLLAMA_GRAPH_EXTRACTION_ENABLED: bool = False
    OLLAMA_GRAPH_MODEL: str = "qwen3:8b"

    # Coordinator timing settings
    COORDINATOR_BOOST_TIMEOUT: int = 30
    COORDINATOR_HEALTH_CACHE_S: int = 60

    # Engine worker pool
    WORKER_CONCURRENCY: int = 2
    WORKER_RETRY_BACKOFF_S: int = 5

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 100
    RATE_LIMIT_WINDOW: int = 60  # seconds

    # Email (for future password reset)
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    EMAIL_FROM: str = "noreply@nexusai.local"

    # Logging
    LOG_LEVEL: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    LOG_FORMAT: str = "json"

    @field_validator("SECRET_KEY", mode="before")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if not v or len(v) < 32:
            import secrets
            return secrets.token_urlsafe(32)
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    @field_validator("CORS_ALLOW_METHODS", "CORS_ALLOW_HEADERS", "STORAGE_ALLOWED_TYPES", mode="before")
    @classmethod
    def parse_comma_list(cls, v: str | List[str]) -> List[str]:
        if isinstance(v, str):
            return [item.strip() for item in v.split(",")]
        return v


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()