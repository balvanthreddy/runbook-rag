"""Reciprocal Rank Fusion (RRF) for combining ranked result lists.

Vector similarity and ``ts_rank`` scores live on incomparable scales, so
score-based mixing would need per-corpus weight tuning. RRF combines the
*ranks* instead: ``score(d) = Σ 1 / (k + rank_i(d))``. It is scale-free,
robust, and the standard baseline for hybrid retrieval — see ADR-0002.
"""

from __future__ import annotations

from collections.abc import Sequence

from runbook_rag.models import SearchResult

DEFAULT_RRF_K = 60


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[SearchResult]],
    limit: int,
    k: int = DEFAULT_RRF_K,
) -> list[SearchResult]:
    """Fuse ranked lists into a single list of at most ``limit`` results.

    ``k`` dampens the dominance of top ranks; 60 is the value from the
    original Cormack et al. paper and works well without tuning.
    """
    if k < 1:
        raise ValueError("k must be >= 1")

    scores: dict[str, float] = {}
    best: dict[str, SearchResult] = {}

    for ranking in rankings:
        for rank, result in enumerate(ranking, start=1):
            scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + 1.0 / (k + rank)
            # Keep one representative per chunk for metadata purposes.
            best.setdefault(result.chunk_id, result)

    fused = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return [
        SearchResult(
            chunk_id=chunk_id,
            document_id=best[chunk_id].document_id,
            source_path=best[chunk_id].source_path,
            title=best[chunk_id].title,
            heading_path=best[chunk_id].heading_path,
            content=best[chunk_id].content,
            chunk_index=best[chunk_id].chunk_index,
            score=score,
        )
        for chunk_id, score in fused[:limit]
    ]
