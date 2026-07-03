"""Hybrid retriever: vector + keyword legs fused with RRF."""

from __future__ import annotations

import asyncio

from runbook_rag.logging import get_logger
from runbook_rag.models import SearchResult
from runbook_rag.retrieval.embeddings import Embedder, EmbeddingError
from runbook_rag.retrieval.fusion import reciprocal_rank_fusion
from runbook_rag.retrieval.store import VectorStore

logger = get_logger(__name__)


class HybridRetriever:
    """Runs both retrieval legs concurrently and fuses the rankings.

    If the embedding backend is down, retrieval degrades to keyword-only
    instead of failing the request — on-call users still get an answer
    sourced from real documents, and the degradation is logged and counted.
    """

    def __init__(self, store: VectorStore, embedder: Embedder, candidates: int = 20) -> None:
        self._store = store
        self._embedder = embedder
        self._candidates = candidates

    async def retrieve(self, question: str, top_k: int) -> tuple[list[SearchResult], bool]:
        """Return (fused results, degraded) for ``question``."""
        vector_results, keyword_results, degraded = await self._run_legs(question)
        fused = reciprocal_rank_fusion([vector_results, keyword_results], limit=top_k)
        logger.debug(
            "retrieval_complete",
            vector_hits=len(vector_results),
            keyword_hits=len(keyword_results),
            fused=len(fused),
            degraded=degraded,
        )
        return fused, degraded

    async def _run_legs(
        self, question: str
    ) -> tuple[list[SearchResult], list[SearchResult], bool]:
        keyword_task = asyncio.create_task(
            self._store.keyword_search(question, self._candidates)
        )
        degraded = False
        try:
            embedding = (await self._embedder.embed([question]))[0]
            vector_results = await self._store.vector_search(embedding, self._candidates)
        except EmbeddingError as exc:
            logger.warning("vector_leg_degraded", error=str(exc))
            vector_results = []
            degraded = True
        keyword_results = await keyword_task
        return vector_results, keyword_results, degraded
