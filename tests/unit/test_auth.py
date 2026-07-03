from __future__ import annotations

import pytest
from fastapi import HTTPException

from runbook_rag.api.dependencies import require_api_key
from runbook_rag.config import Settings


def _settings(keys: str) -> Settings:
    return Settings(_env_file=None, api_keys=keys)


async def test_auth_disabled_when_no_keys_configured() -> None:
    await require_api_key(settings=_settings(""), provided=None)


async def test_valid_key_accepted() -> None:
    await require_api_key(settings=_settings("k1,k2"), provided="k2")


async def test_missing_key_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        await require_api_key(settings=_settings("k1"), provided=None)
    assert exc.value.status_code == 401


async def test_wrong_key_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        await require_api_key(settings=_settings("k1"), provided="nope")
    assert exc.value.status_code == 401
