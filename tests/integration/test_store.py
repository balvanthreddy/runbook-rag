from __future__ import annotations

from runbook_rag.models import Chunk
from runbook_rag.retrieval.embeddings import FakeEmbedder

EMBEDDING_DIM = 64


async def _embed(texts: list[str]) -> list[list[float]]:
    return await FakeEmbedder(dim=EMBEDDING_DIM).embed(texts)


def _chunks(*contents: str) -> list[Chunk]:
    return [Chunk(content=c, chunk_index=i, heading_path="H") for i, c in enumerate(contents)]


async def test_insert_then_unchanged_then_update(store) -> None:  # type: ignore[no-untyped-def]
    path = store.path("runbook.md")
    chunks = _chunks("alpha content", "beta content")
    embeddings = await _embed([c.content for c in chunks])

    first = await store.upsert_document(path, "Runbook", "sum-1", {}, chunks, embeddings)
    assert first.action == "inserted"
    assert first.chunk_count == 2

    assert await store.get_checksum(path) == "sum-1"

    # Same checksum → caller skips; store also guards internally.
    again = await store.upsert_document(path, "Runbook", "sum-1", {}, chunks, embeddings)
    assert again.action == "unchanged"

    # Shrinking document must not leave stale chunks behind.
    smaller = _chunks("gamma only")
    updated = await store.upsert_document(
        path, "Runbook", "sum-2", {}, smaller, await _embed(["gamma only"])
    )
    assert updated.action == "updated"

    docs = await store.list_documents()
    row = next(d for d in docs if d["source_path"] == path)
    assert row["chunk_count"] == 1


async def test_keyword_search_finds_exact_terms(store) -> None:  # type: ignore[no-untyped-def]
    path = store.path("failover.md")
    chunks = _chunks(
        "Force a failover with aws rds reboot-db-instance --force-failover",
        "Check replication lag before starting the procedure",
    )
    await store.upsert_document(
        path, "Failover", "sum-kw", {}, chunks, await _embed([c.content for c in chunks])
    )

    results = await store.keyword_search("force a failover of the rds instance", limit=5)
    assert any(r.source_path == path and "force-failover" in r.content for r in results)


async def test_vector_search_returns_ranked_results(store) -> None:  # type: ignore[no-untyped-def]
    path = store.path("vectors.md")
    chunks = _chunks("first chunk", "second chunk")
    embeddings = await _embed([c.content for c in chunks])
    await store.upsert_document(path, "Vectors", "sum-vec", {}, chunks, embeddings)

    # Query with an exact stored embedding: that chunk must rank first.
    results = await store.vector_search(embeddings[0], limit=3)
    assert results
    assert results[0].content == "first chunk"
    assert results[0].score >= results[-1].score


async def test_delete_document_cascades(store) -> None:  # type: ignore[no-untyped-def]
    path = store.path("todelete.md")
    chunks = _chunks("temporary content")
    await store.upsert_document(
        path, "Temp", "sum-del", {}, chunks, await _embed(["temporary content"])
    )
    assert await store.delete_document(path) is True
    assert await store.get_checksum(path) is None
    assert await store.delete_document(path) is False
