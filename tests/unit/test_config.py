from __future__ import annotations

import pytest
from pydantic import ValidationError

from runbook_rag.config import Settings


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_api_keys_parse_and_strip() -> None:
    settings = _settings(api_keys=" key-a , key-b ,, ")
    assert settings.api_key_set == frozenset({"key-a", "key-b"})


def test_empty_api_keys_disable_auth() -> None:
    assert _settings(api_keys="").api_key_set == frozenset()


def test_secrets_are_not_printable() -> None:
    settings = _settings(llm_api_key="super-secret")
    assert "super-secret" not in repr(settings)
    assert settings.llm_api_key.get_secret_value() == "super-secret"


def test_invalid_top_k_rejected() -> None:
    with pytest.raises(ValidationError):
        _settings(retrieval_top_k=0)


def test_env_prefix_applies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_RETRIEVAL_TOP_K", "9")
    assert Settings(_env_file=None).retrieval_top_k == 9
