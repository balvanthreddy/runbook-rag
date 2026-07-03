"""End-to-end API tests: real Postgres, fake embedding/LLM providers.

Covers the full path a production request takes — routing, auth,
retrieval SQL, fusion, generation, citation validation, serialization —
with deterministic providers so failures always mean *our* code broke.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from runbook_rag.api.main import create_app
from runbook_rag.config import EmbeddingProvider, LLMProvider, Settings
from runbook_rag.ingestion.pipeline import IngestionPipeline
from runbook_rag.retrieval.embeddings import FakeEmbedder
from runbook_rag.retrieval.store import VectorStore

TEST_DSN = os.environ.get("RAG_TEST_DATABASE_URL", "")
SAMPLE_DOCS = Path(__file__).resolve().parents[2] / "sample_docs"
EMBEDDING_DIM = 64
API_KEY = "integration-test-key"


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        database_url=TEST_DSN,
        embedding_provider=EmbeddingProvider.FAKE,
        embedding_dim=EMBEDDING_DIM,
        llm_provider=LLMProvider.FAKE,
        api_keys=API_KEY,
        log_format="console",
    )


@pytest.fixture()
async def client() -> AsyncIterator[httpx.AsyncClient]:
    settings = _settings()

    # Seed the corpus once through the real ingestion pipeline.
    store = await VectorStore.connect(TEST_DSN, embedding_dim=EMBEDDING_DIM, min_size=1, max_size=4)
    await IngestionPipeline(store, FakeEmbedder(dim=EMBEDDING_DIM), settings).run(SAMPLE_DOCS)
    await store.close()

    app = create_app(settings)
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
        _Lifespan(app),
    ):
        yield http


class _Lifespan:
    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        self._app = app
        self._cm = None

    async def __aenter__(self) -> None:
        self._cm = self._app.router.lifespan_context(self._app)
        await self._cm.__aenter__()

    async def __aexit__(self, *exc) -> None:  # type: ignore[no-untyped-def]
        await self._cm.__aexit__(*exc)


AUTH = {"X-API-Key": API_KEY}


async def test_health_endpoints(client: httpx.AsyncClient) -> None:
    assert (await client.get("/healthz")).status_code == 200
    ready = await client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ok"


async def test_auth_is_enforced_on_v1(client: httpx.AsyncClient) -> None:
    unauthenticated = await client.post("/v1/query", json={"question": "how do I fail over?"})
    assert unauthenticated.status_code == 401
    assert (await client.get("/v1/documents", headers=AUTH)).status_code == 200


async def test_query_returns_grounded_cited_answer(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/query",
        json={"question": "How do I force a failover of the prod-app-db RDS instance?"},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["grounded"] is True
    assert body["citations"], "expected at least one citation"
    assert body["timings"]["total_ms"] > 0
    # Keyword leg is real: the failover runbook must be among the citations.
    cited = {c["source_path"] for c in body["citations"]}
    assert "databases/postgres-failover.md" in cited


async def test_search_returns_ranked_chunks(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/v1/search",
        json={"question": "node has DiskPressure how do I reclaim space", "top_k": 5},
        headers=AUTH,
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert results
    assert any(r["source_path"] == "kubernetes/node-disk-pressure.md" for r in results)


async def test_validation_rejects_bad_input(client: httpx.AsyncClient) -> None:
    too_short = await client.post("/v1/query", json={"question": "hi"}, headers=AUTH)
    assert too_short.status_code == 422
    bad_top_k = await client.post(
        "/v1/query", json={"question": "valid question", "top_k": 999}, headers=AUTH
    )
    assert bad_top_k.status_code == 422


async def test_documents_listing_reflects_corpus(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/documents", headers=AUTH)
    body = response.json()
    paths = {d["source_path"] for d in body["documents"]}
    assert "kubernetes/pod-crashloopbackoff.md" in paths
    assert body["total"] >= 6


async def test_request_id_propagates(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz", headers={"X-Request-ID": "trace-me-123"})
    assert response.headers["X-Request-ID"] == "trace-me-123"
