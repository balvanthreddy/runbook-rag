from __future__ import annotations

from runbook_rag.models import SearchResult
from runbook_rag.retrieval.embeddings import EmbeddingError, FakeEmbedder
from runbook_rag.retrieval.retriever import HybridRetriever


def _result(chunk_id: str) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id="d",
        source_path=f"{chunk_id}.md",
        title=chunk_id,
        heading_path="",
        content="content",
        chunk_index=0,
        score=1.0,
    )


class StubStore:
    def __init__(
        self, vector: list[SearchResult] | None = None, keyword: list[SearchResult] | None = None
    ) -> None:
        self._vector = vector or []
        self._keyword = keyword or []
        self.vector_calls = 0
        self.keyword_calls = 0

    async def vector_search(self, embedding: list[float], limit: int) -> list[SearchResult]:
        self.vector_calls += 1
        return self._vector[:limit]

    async def keyword_search(self, text: str, limit: int) -> list[SearchResult]:
        self.keyword_calls += 1
        return self._keyword[:limit]


class BrokenEmbedder:
    dim = 8

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("backend down")

    async def aclose(self) -> None:
        return None


async def test_both_legs_run_and_fuse() -> None:
    store = StubStore(vector=[_result("v1"), _result("both")], keyword=[_result("both")])
    retriever = HybridRetriever(store, FakeEmbedder(dim=8), candidates=10)  # type: ignore[arg-type]

    results, degraded = await retriever.retrieve("question", top_k=3)

    assert not degraded
    assert store.vector_calls == 1
    assert store.keyword_calls == 1
    assert results[0].chunk_id == "both"  # present in both legs → fused to top


async def test_embedding_failure_degrades_to_keyword_only() -> None:
    store = StubStore(keyword=[_result("kw1"), _result("kw2")])
    retriever = HybridRetriever(store, BrokenEmbedder(), candidates=10)  # type: ignore[arg-type]

    results, degraded = await retriever.retrieve("question", top_k=5)

    assert degraded
    assert store.vector_calls == 0
    assert [r.chunk_id for r in results] == ["kw1", "kw2"]


async def test_top_k_limits_fused_results() -> None:
    store = StubStore(keyword=[_result(f"k{i}") for i in range(10)])
    retriever = HybridRetriever(store, FakeEmbedder(dim=8), candidates=10)  # type: ignore[arg-type]

    results, _ = await retriever.retrieve("question", top_k=4)
    assert len(results) == 4
