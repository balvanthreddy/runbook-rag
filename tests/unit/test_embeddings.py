from __future__ import annotations

import httpx
import pytest

from runbook_rag.retrieval.embeddings import (
    EmbeddingError,
    FakeEmbedder,
    OpenAICompatibleEmbedder,
)


class TestFakeEmbedder:
    async def test_deterministic(self) -> None:
        embedder = FakeEmbedder(dim=32)
        first = await embedder.embed(["hello world"])
        second = await embedder.embed(["hello world"])
        assert first == second

    async def test_distinct_inputs_distinct_vectors(self) -> None:
        embedder = FakeEmbedder(dim=32)
        vectors = await embedder.embed(["alpha", "beta"])
        assert vectors[0] != vectors[1]

    async def test_dimension_and_normalization(self) -> None:
        embedder = FakeEmbedder(dim=48)
        [vector] = await embedder.embed(["text"])
        assert len(vector) == 48
        assert sum(v * v for v in vector) == pytest.approx(1.0, abs=1e-6)


def _mock_embedder(handler: httpx.MockTransport, dim: int = 3) -> OpenAICompatibleEmbedder:
    embedder = OpenAICompatibleEmbedder(
        base_url="https://llm.test/v1", api_key="test-key", model="test-model", dim=dim
    )
    embedder._client = httpx.AsyncClient(base_url="https://llm.test/v1", transport=handler)
    return embedder


class TestOpenAICompatibleEmbedder:
    async def test_happy_path(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]}]})

        embedder = _mock_embedder(httpx.MockTransport(respond))
        assert await embedder.embed(["one"]) == [[0.1, 0.2, 0.3]]

    async def test_empty_input_short_circuits(self) -> None:
        def explode(request: httpx.Request) -> httpx.Response:
            raise AssertionError("must not call backend for empty input")

        embedder = _mock_embedder(httpx.MockTransport(explode))
        assert await embedder.embed([]) == []

    async def test_http_error_wrapped(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="rate limited")

        embedder = _mock_embedder(httpx.MockTransport(respond))
        with pytest.raises(EmbeddingError, match="429"):
            await embedder.embed(["one"])

    async def test_dimension_mismatch_detected(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})

        embedder = _mock_embedder(httpx.MockTransport(respond), dim=3)
        with pytest.raises(EmbeddingError, match="dimension"):
            await embedder.embed(["one"])

    async def test_count_mismatch_detected(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": []})

        embedder = _mock_embedder(httpx.MockTransport(respond))
        with pytest.raises(EmbeddingError, match="0 vectors for 1"):
            await embedder.embed(["one"])
