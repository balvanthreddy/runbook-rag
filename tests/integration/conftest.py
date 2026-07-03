"""Integration fixtures.

These tests need a real PostgreSQL with pgvector. Point
``RAG_TEST_DATABASE_URL`` at one (CI uses a pgvector service container;
locally: ``make db-up`` then
``export RAG_TEST_DATABASE_URL=postgresql://runbook:runbook@localhost:5432/runbook_rag``).
Without it, the whole directory is skipped.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from runbook_rag.retrieval.store import VectorStore

TEST_DSN = os.environ.get("RAG_TEST_DATABASE_URL")

_THIS_DIR = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # This hook sees every collected item in the session; only touch ours.
    for item in items:
        if not Path(str(item.path)).is_relative_to(_THIS_DIR):
            continue
        item.add_marker(pytest.mark.integration)
        if TEST_DSN is None:
            item.add_marker(
                pytest.mark.skip(reason="RAG_TEST_DATABASE_URL not set; see tests/integration")
            )


EMBEDDING_DIM = 64


@pytest.fixture()
async def store() -> AsyncIterator[VectorStore]:
    assert TEST_DSN is not None
    vs = await VectorStore.connect(TEST_DSN, embedding_dim=EMBEDDING_DIM, min_size=1, max_size=4)
    # Isolate each test run: unique prefix, cleaned afterwards.
    marker = f"itest-{uuid.uuid4().hex[:8]}"
    yield_store = _PrefixedStore(vs, marker)
    try:
        yield yield_store  # type: ignore[misc]
    finally:
        async with vs._pool.acquire() as conn:
            await conn.execute("DELETE FROM documents WHERE source_path LIKE $1", f"{marker}%")
        await vs.close()


class _PrefixedStore:
    """Thin proxy that namespaces source paths per test run."""

    def __init__(self, inner: VectorStore, marker: str) -> None:
        self.inner = inner
        self.marker = marker

    def path(self, source_path: str) -> str:
        return f"{self.marker}/{source_path}"

    def __getattr__(self, name: str) -> object:
        return getattr(self.inner, name)
