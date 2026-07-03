"""Embedding provider abstraction.

The service depends on the :class:`Embedder` protocol, not a vendor SDK.
``OpenAICompatibleEmbedder`` covers OpenAI itself plus every server that
speaks the same wire format (vLLM, Ollama, LiteLLM, Azure OpenAI), which is
the pragmatic industry standard. ``FakeEmbedder`` gives deterministic,
offline vectors for tests and air-gapped demos.
"""

from __future__ import annotations

import hashlib
import math
from typing import Protocol

import httpx

from runbook_rag.config import EmbeddingProvider, Settings
from runbook_rag.logging import get_logger

logger = get_logger(__name__)


class EmbeddingError(RuntimeError):
    """Raised when the embedding backend fails or misbehaves."""


class Embedder(Protocol):
    dim: int

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per input text, in order."""
        ...

    async def aclose(self) -> None: ...


class OpenAICompatibleEmbedder:
    """Client for any /v1/embeddings-compatible endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        dim: int,
        timeout: float = 30.0,
    ) -> None:
        self.dim = dim
        self._model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=timeout,
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            response = await self._client.post(
                "/embeddings", json={"model": self._model, "input": texts}
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(
                f"Embedding backend returned {exc.response.status_code}: "
                f"{exc.response.text[:500]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Embedding backend unreachable: {exc}") from exc

        payload = response.json()
        vectors = [item["embedding"] for item in payload.get("data", [])]
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"Backend returned {len(vectors)} vectors for {len(texts)} inputs"
            )
        for vector in vectors:
            if len(vector) != self.dim:
                raise EmbeddingError(
                    f"Backend returned dimension {len(vector)}, expected {self.dim}; "
                    "check RAG_EMBEDDING_DIM matches the model"
                )
        return vectors

    async def aclose(self) -> None:
        await self._client.aclose()


class FakeEmbedder:
    """Deterministic hash-based embeddings for tests and offline development.

    Not semantically meaningful — hybrid retrieval still works through the
    keyword leg, which is exactly what CI relies on.
    """

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        values: list[float] = []
        counter = 0
        while len(values) < self.dim:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            values.extend(b / 255.0 - 0.5 for b in digest)
            counter += 1
        vector = values[: self.dim]
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    async def aclose(self) -> None:  # pragma: no cover - nothing to close
        return None


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider is EmbeddingProvider.FAKE:
        return FakeEmbedder(dim=settings.embedding_dim)
    return OpenAICompatibleEmbedder(
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key.get_secret_value(),
        model=settings.embedding_model,
        dim=settings.embedding_dim,
    )
