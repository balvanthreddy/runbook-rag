from __future__ import annotations

from pathlib import Path

import pytest

from runbook_rag.evals.runner import EvalRunner, GoldenCase, Thresholds, load_golden_set
from runbook_rag.generation.answerer import Answerer
from runbook_rag.generation.llm import FakeLLM
from runbook_rag.models import SearchResult


class StubRetriever:
    """Maps each question to a fixed result list."""

    def __init__(self, mapping: dict[str, list[SearchResult]]) -> None:
        self._mapping = mapping

    async def retrieve(self, question: str, top_k: int) -> tuple[list[SearchResult], bool]:
        return self._mapping.get(question, [])[:top_k], False


def _result(source: str) -> SearchResult:
    return SearchResult(
        chunk_id=source,
        document_id="d",
        source_path=source,
        title=source,
        heading_path="",
        content="Follow the documented procedure.",
        chunk_index=0,
        score=1.0,
    )


async def test_report_scores_hits_and_citations() -> None:
    retriever = StubRetriever(
        {
            "good question": [_result("right.md")],
            "bad question": [_result("wrong.md")],
        }
    )
    runner = EvalRunner(retriever, Answerer(FakeLLM()), top_k=5)  # type: ignore[arg-type]
    cases = [
        GoldenCase(id="hit", question="good question", expected_sources=("right.md",)),
        GoldenCase(id="miss", question="bad question", expected_sources=("right.md",)),
    ]
    report = await runner.run(cases, Thresholds())

    assert report.total_cases == 2
    assert report.retrieval_hit_rate == 0.5
    assert report.grounded_rate == 1.0  # FakeLLM cites [1] whenever context exists
    assert report.citation_accuracy == 0.5
    assert not report.passed  # 0.5 < default 0.8 threshold


async def test_thresholds_gate_pass() -> None:
    retriever = StubRetriever({"q": [_result("doc.md")]})
    runner = EvalRunner(retriever, Answerer(FakeLLM()), top_k=5)  # type: ignore[arg-type]
    cases = [GoldenCase(id="only", question="q", expected_sources=("doc.md",))]
    lenient = Thresholds(retrieval_hit_rate=1.0, citation_accuracy=1.0, grounded_rate=1.0)
    report = await runner.run(cases, lenient)
    assert report.passed


def test_golden_set_loads_and_validates(tmp_path: Path) -> None:
    path = tmp_path / "golden.yaml"
    path.write_text(
        """
thresholds:
  retrieval_hit_rate: 0.9
cases:
  - id: one
    question: "how do I fail over postgres?"
    expected_sources: [db/failover.md]
    must_include: ["force-failover"]
""",
        encoding="utf-8",
    )
    cases, thresholds = load_golden_set(path)
    assert cases[0].must_include == ("force-failover",)
    assert thresholds.retrieval_hit_rate == 0.9
    assert thresholds.citation_accuracy == 0.7  # default preserved


def test_empty_golden_set_rejected(tmp_path: Path) -> None:
    path = tmp_path / "golden.yaml"
    path.write_text("cases: []", encoding="utf-8")
    with pytest.raises(ValueError, match="no cases"):
        load_golden_set(path)
