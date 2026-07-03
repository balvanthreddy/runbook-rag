"""Evaluation harness.

Runs a golden dataset of operational questions against the live pipeline
and scores three things:

- **retrieval hit rate** — did any expected source appear in the top-k?
- **citation accuracy** — of grounded answers, did at least one citation
  point at an expected source?
- **grounded rate** — how often did the system produce a cited answer at
  all (refusals on answerable questions are failures too)?

The harness gates CI: a change that silently degrades retrieval or
grounding fails the build, the same way a unit-test regression would.
Results optionally log to MLflow when the extra is installed and
``MLFLOW_TRACKING_URI`` is set.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from runbook_rag.generation.answerer import Answerer
from runbook_rag.logging import get_logger
from runbook_rag.retrieval.retriever import HybridRetriever

logger = get_logger(__name__)


@dataclass(frozen=True)
class GoldenCase:
    id: str
    question: str
    expected_sources: tuple[str, ...]
    must_include: tuple[str, ...] = ()


@dataclass(frozen=True)
class Thresholds:
    retrieval_hit_rate: float = 0.8
    citation_accuracy: float = 0.7
    grounded_rate: float = 0.75


@dataclass
class CaseResult:
    case_id: str
    retrieval_hit: bool
    grounded: bool
    citation_correct: bool
    keywords_present: bool
    retrieved_sources: list[str] = field(default_factory=list)
    cited_sources: list[str] = field(default_factory=list)
    answer_preview: str = ""


@dataclass
class EvalReport:
    total_cases: int
    retrieval_hit_rate: float
    citation_accuracy: float
    grounded_rate: float
    keyword_pass_rate: float
    passed: bool
    duration_seconds: float
    thresholds: Thresholds
    cases: list[CaseResult]

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def load_golden_set(path: Path) -> tuple[list[GoldenCase], Thresholds]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    thresholds = Thresholds(**data.get("thresholds", {}))
    cases = [
        GoldenCase(
            id=case["id"],
            question=case["question"],
            expected_sources=tuple(case["expected_sources"]),
            must_include=tuple(case.get("must_include", ())),
        )
        for case in data["cases"]
    ]
    if not cases:
        raise ValueError(f"Golden set {path} contains no cases")
    return cases, thresholds


class EvalRunner:
    def __init__(self, retriever: HybridRetriever, answerer: Answerer, top_k: int = 5) -> None:
        self._retriever = retriever
        self._answerer = answerer
        self._top_k = top_k

    async def run(self, cases: list[GoldenCase], thresholds: Thresholds) -> EvalReport:
        started = time.perf_counter()
        results = [await self._run_case(case) for case in cases]

        total = len(results)
        grounded = [r for r in results if r.grounded]
        report = EvalReport(
            total_cases=total,
            retrieval_hit_rate=sum(r.retrieval_hit for r in results) / total,
            citation_accuracy=(
                sum(r.citation_correct for r in grounded) / len(grounded) if grounded else 0.0
            ),
            grounded_rate=len(grounded) / total,
            keyword_pass_rate=sum(r.keywords_present for r in results) / total,
            passed=False,
            duration_seconds=round(time.perf_counter() - started, 2),
            thresholds=thresholds,
            cases=results,
        )
        report.passed = (
            report.retrieval_hit_rate >= thresholds.retrieval_hit_rate
            and report.citation_accuracy >= thresholds.citation_accuracy
            and report.grounded_rate >= thresholds.grounded_rate
        )
        _maybe_log_mlflow(report)
        return report

    async def _run_case(self, case: GoldenCase) -> CaseResult:
        retrieved, _ = await self._retriever.retrieve(case.question, self._top_k)
        retrieved_sources = [r.source_path for r in retrieved]
        retrieval_hit = any(src in case.expected_sources for src in retrieved_sources)

        answer = await self._answerer.answer(case.question, retrieved)
        cited_sources = [c.source_path for c in answer.citations]
        citation_correct = any(src in case.expected_sources for src in cited_sources)
        answer_lower = answer.text.lower()
        keywords_present = all(kw.lower() in answer_lower for kw in case.must_include)

        result = CaseResult(
            case_id=case.id,
            retrieval_hit=retrieval_hit,
            grounded=answer.grounded,
            citation_correct=citation_correct,
            keywords_present=keywords_present,
            retrieved_sources=retrieved_sources,
            cited_sources=cited_sources,
            answer_preview=answer.text[:200],
        )
        logger.info(
            "eval_case",
            case=case.id,
            retrieval_hit=retrieval_hit,
            grounded=answer.grounded,
            citation_correct=citation_correct,
        )
        return result


def _maybe_log_mlflow(report: EvalReport) -> None:
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        return
    try:
        import mlflow
    except ImportError:
        logger.warning("mlflow_not_installed", hint="pip install runbook-rag[mlflow]")
        return

    with mlflow.start_run(run_name="runbook-rag-eval"):
        mlflow.log_metrics(
            {
                "retrieval_hit_rate": report.retrieval_hit_rate,
                "citation_accuracy": report.citation_accuracy,
                "grounded_rate": report.grounded_rate,
                "keyword_pass_rate": report.keyword_pass_rate,
                "duration_seconds": report.duration_seconds,
            }
        )
        mlflow.log_text(report.to_json(), "eval_report.json")
    logger.info("mlflow_logged")
