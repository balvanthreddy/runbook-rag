from __future__ import annotations

import pytest

from runbook_rag.models import SearchResult
from runbook_rag.retrieval.fusion import reciprocal_rank_fusion


def _result(chunk_id: str, score: float = 1.0) -> SearchResult:
    return SearchResult(
        chunk_id=chunk_id,
        document_id=f"doc-{chunk_id}",
        source_path=f"{chunk_id}.md",
        title=chunk_id,
        heading_path="",
        content=f"content {chunk_id}",
        chunk_index=0,
        score=score,
    )


def test_chunk_in_both_lists_outranks_single_list_chunks() -> None:
    vector = [_result("a"), _result("b"), _result("c")]
    keyword = [_result("d"), _result("b"), _result("e")]
    fused = reciprocal_rank_fusion([vector, keyword], limit=5)
    assert fused[0].chunk_id == "b"


def test_limit_is_respected() -> None:
    ranking = [_result(f"c{i}") for i in range(10)]
    assert len(reciprocal_rank_fusion([ranking], limit=3)) == 3


def test_empty_legs_are_handled() -> None:
    assert reciprocal_rank_fusion([[], []], limit=5) == []
    only_keyword = reciprocal_rank_fusion([[], [_result("a")]], limit=5)
    assert [r.chunk_id for r in only_keyword] == ["a"]


def test_scores_are_rrf_not_raw() -> None:
    fused = reciprocal_rank_fusion([[_result("a", score=0.99)]], limit=1, k=60)
    assert fused[0].score == pytest.approx(1 / 61)


def test_deterministic_tiebreak() -> None:
    # Same rank in disjoint legs → identical RRF score; order must be stable.
    first = reciprocal_rank_fusion([[_result("x")], [_result("y")]], limit=2)
    second = reciprocal_rank_fusion([[_result("x")], [_result("y")]], limit=2)
    assert [r.chunk_id for r in first] == [r.chunk_id for r in second]


def test_invalid_k_rejected() -> None:
    with pytest.raises(ValueError, match="k must be"):
        reciprocal_rank_fusion([[_result("a")]], limit=1, k=0)
