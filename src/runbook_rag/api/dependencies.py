"""FastAPI dependencies: application state access and API-key auth."""

from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader

from runbook_rag.config import Settings
from runbook_rag.generation.answerer import Answerer
from runbook_rag.retrieval.retriever import HybridRetriever
from runbook_rag.retrieval.store import VectorStore

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def get_store(request: Request) -> VectorStore:
    return request.app.state.store  # type: ignore[no-any-return]


def get_retriever(request: Request) -> HybridRetriever:
    return request.app.state.retriever  # type: ignore[no-any-return]


def get_answerer(request: Request) -> Answerer:
    return request.app.state.answerer  # type: ignore[no-any-return]


async def require_api_key(
    settings: Settings = Depends(get_app_settings),
    provided: str | None = Depends(_api_key_header),
) -> None:
    """Reject requests without a valid key when auth is enabled.

    Comparison is constant-time to avoid timing side channels. When no keys
    are configured the check is a no-op — acceptable for local development,
    and the deployment guide requires keys (or an authenticating proxy) in
    any shared environment.
    """
    keys = settings.api_key_set
    if not keys:
        return
    if provided and any(secrets.compare_digest(provided, key) for key in keys):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )
