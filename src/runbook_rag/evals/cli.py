"""Evaluation CLI.

Usage::

    runbook-rag-eval --golden-set evals/golden_set.yaml --report evals/reports/latest.json

Exit codes: 0 = thresholds met, 1 = thresholds missed, 2 = harness error.
Designed to run in CI after ingesting the sample corpus.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from runbook_rag.config import get_settings
from runbook_rag.evals.runner import EvalRunner, load_golden_set
from runbook_rag.generation.answerer import Answerer
from runbook_rag.generation.llm import build_llm
from runbook_rag.logging import configure_logging
from runbook_rag.retrieval.embeddings import build_embedder
from runbook_rag.retrieval.retriever import HybridRetriever
from runbook_rag.retrieval.store import VectorStore


async def _run(golden_set: Path, report_path: Path | None) -> int:
    settings = get_settings()
    cases, thresholds = load_golden_set(golden_set)

    store = await VectorStore.connect(
        settings.database_url, embedding_dim=settings.embedding_dim, min_size=1, max_size=4
    )
    embedder = build_embedder(settings)
    llm = build_llm(settings)
    try:
        runner = EvalRunner(
            HybridRetriever(store, embedder, settings.retrieval_candidates),
            Answerer(llm),
            top_k=settings.retrieval_top_k,
        )
        report = await runner.run(cases, thresholds)
    finally:
        await embedder.aclose()
        await llm.aclose()
        await store.close()

    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.to_json(), encoding="utf-8")

    print(
        f"cases={report.total_cases} "
        f"retrieval_hit_rate={report.retrieval_hit_rate:.2f} "
        f"(min {thresholds.retrieval_hit_rate}) "
        f"citation_accuracy={report.citation_accuracy:.2f} "
        f"(min {thresholds.citation_accuracy}) "
        f"grounded_rate={report.grounded_rate:.2f} "
        f"(min {thresholds.grounded_rate})"
    )
    for case in report.cases:
        status = "PASS" if (case.retrieval_hit and case.grounded) else "FAIL"
        print(f"  [{status}] {case.case_id}")

    print("EVAL PASSED" if report.passed else "EVAL FAILED", file=sys.stderr)
    return 0 if report.passed else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the golden-set evaluation")
    parser.add_argument("--golden-set", type=Path, default=Path("evals/golden_set.yaml"))
    parser.add_argument("--report", type=Path, default=None, help="Write JSON report here")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    try:
        raise SystemExit(asyncio.run(_run(args.golden_set, args.report)))
    except (FileNotFoundError, ValueError) as exc:
        print(f"eval harness error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
