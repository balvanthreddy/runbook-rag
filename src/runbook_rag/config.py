"""Application settings.

All configuration comes from environment variables (prefix ``RAG_``) or an
optional local ``.env`` file. Secrets are never read from files inside the
repository and never have working defaults, so a misconfigured deployment
fails loudly instead of silently calling the wrong backend.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class EmbeddingProvider(str, Enum):
    OPENAI_COMPATIBLE = "openai_compatible"
    FAKE = "fake"


class LLMProvider(str, Enum):
    OPENAI_COMPATIBLE = "openai_compatible"
    BEDROCK = "bedrock"
    FAKE = "fake"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RAG_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core
    database_url: str = Field(
        default="postgresql://runbook:runbook@localhost:5432/runbook_rag",
        description="PostgreSQL DSN; the database must have the pgvector extension available.",
    )
    db_pool_min_size: int = 2
    db_pool_max_size: int = 10
    log_level: str = "INFO"
    log_format: str = "console"  # console | json

    # API
    api_keys: str = Field(
        default="",
        description="Comma-separated API keys. Empty disables auth (local dev only).",
    )
    cors_allow_origins: str = ""

    # Embeddings
    embedding_provider: EmbeddingProvider = EmbeddingProvider.OPENAI_COMPATIBLE
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_api_key: SecretStr = SecretStr("")
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    # LLM
    llm_provider: LLMProvider = LLMProvider.OPENAI_COMPATIBLE
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "gpt-4o-mini"
    llm_max_tokens: int = 1024
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 60.0

    # Retrieval
    retrieval_top_k: int = 5
    retrieval_candidates: int = 20

    # Ingestion
    chunk_max_chars: int = 1600
    chunk_overlap_chars: int = 200
    embed_batch_size: int = 32

    @field_validator("retrieval_top_k", "retrieval_candidates", "embed_batch_size")
    @classmethod
    def _positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("must be >= 1")
        return value

    @field_validator("chunk_overlap_chars")
    @classmethod
    def _overlap_sane(cls, value: int) -> int:
        if value < 0:
            raise ValueError("must be >= 0")
        return value

    @property
    def api_key_set(self) -> frozenset[str]:
        return frozenset(k.strip() for k in self.api_keys.split(",") if k.strip())

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return process-wide settings; cached so every module sees one instance."""
    return Settings()
