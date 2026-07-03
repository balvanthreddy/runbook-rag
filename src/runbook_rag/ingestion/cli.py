"""Ingestion CLI.

Usage::

    runbook-rag-ingest ./docs-repo
    runbook-rag-ingest ./docs-repo --strict   # non-zero exit on any failure

Runs with direct database access; it is the only write path into the
store (the HTTP API is read-only by design).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from runbook_rag.config import get_settings
from runbook_rag.ingestion.pipeline import IngestionPipeline
from runbook_rag.logging import configure_logging, get_logger
from runbook_rag.retrieval.embeddings import build_embedder
from runbook_rag.retrieval.store import VectorStore

logger = get_logger(__name__)


async def _run(root: Path, strict: bool) -> int:
    settings = get_settings()
    store = await VectorStore.connect(
        settings.database_url,
        embedding_dim=settings.embedding_dim,
        min_size=1,
        max_size=4,
    )
    embedder = build_embedder(settings)
    try:
        stats = await IngestionPipeline(store, embedder, settings).run(root)
    finally:
        await embedder.aclose()
        await store.close()

    for failure in stats.failures:
        print(f"FAILED  {failure}", file=sys.stderr)
    print(
        f"Ingestion finished: {stats.inserted} inserted, {stats.updated} updated, "
        f"{stats.unchanged} unchanged, {stats.failed} failed "
        f"({stats.chunks_written} chunks written)"
    )
    if stats.processed == stats.failed:
        return 2  # nothing succeeded — always an error
    return 1 if strict and stats.failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest runbooks into the vector store")
    parser.add_argument("path", type=Path, help="Directory containing documents")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any single document fails to ingest",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)

    raise SystemExit(asyncio.run(_run(args.path, strict=args.strict)))


if __name__ == "__main__":
    main()
