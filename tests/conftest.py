"""Shared fixtures. Unit tests never touch the network or a database."""

from __future__ import annotations

import pytest

from runbook_rag.config import EmbeddingProvider, LLMProvider, Settings


@pytest.fixture()
def settings() -> Settings:
    """Settings wired to offline providers; construct directly to bypass .env."""
    return Settings(
        _env_file=None,
        database_url="postgresql://unused:unused@localhost:5432/unused",
        embedding_provider=EmbeddingProvider.FAKE,
        embedding_dim=64,
        llm_provider=LLMProvider.FAKE,
        api_keys="",
    )
