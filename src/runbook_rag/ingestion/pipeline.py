"""Ingestion pipeline: discover → chunk → embed → upsert.

Checksums are compared *before* embedding so re-running ingestion over an
unchanged corpus costs zero embedding calls — ingestion is designed to run
on a schedule (CronJob) against a docs repository, where most runs change
nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from runbook_rag.config import Settings
from runbook_rag.ingestion.chunker import chunk_document
from runbook_rag.ingestion.loader import discover_documents
from runbook_rag.logging import get_logger
from runbook_rag.observability.metrics import INGESTED_DOCUMENTS
from runbook_rag.retrieval.embeddings import Embedder, EmbeddingError
from runbook_rag.retrieval.store import VectorStore

logger = get_logger(__name__)


@dataclass
class IngestStats:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    failed: int = 0
    chunks_written: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def processed(self) -> int:
        return self.inserted + self.updated + self.unchanged + self.failed


class IngestionPipeline:
    def __init__(self, store: VectorStore, embedder: Embedder, settings: Settings) -> None:
        self._store = store
        self._embedder = embedder
        self._settings = settings

    async def run(self, root: Path) -> IngestStats:
        stats = IngestStats()

        for document in discover_documents(root):
            try:
                existing = await self._store.get_checksum(document.source_path)
                if existing == document.checksum:
                    stats.unchanged += 1
                    INGESTED_DOCUMENTS.labels(action="unchanged").inc()
                    continue

                chunks = chunk_document(
                    document.content,
                    max_chars=self._settings.chunk_max_chars,
                    overlap_chars=self._settings.chunk_overlap_chars,
                )
                if not chunks:
                    raise ValueError("document produced no chunks")

                embeddings: list[list[float]] = []
                batch_size = self._settings.embed_batch_size
                for start in range(0, len(chunks), batch_size):
                    batch = chunks[start : start + batch_size]
                    embeddings.extend(await self._embedder.embed([c.content for c in batch]))

                outcome = await self._store.upsert_document(
                    source_path=document.source_path,
                    title=document.title,
                    checksum=document.checksum,
                    metadata=document.metadata,
                    chunks=chunks,
                    embeddings=embeddings,
                )
            except (EmbeddingError, ValueError, OSError) as exc:
                stats.failed += 1
                stats.failures.append(f"{document.source_path}: {exc}")
                INGESTED_DOCUMENTS.labels(action="failed").inc()
                logger.error("ingest_failed", source=document.source_path, error=str(exc))
                continue

            if outcome.action == "inserted":
                stats.inserted += 1
            else:
                stats.updated += 1
            stats.chunks_written += outcome.chunk_count
            INGESTED_DOCUMENTS.labels(action=outcome.action).inc()
            logger.info(
                "document_ingested",
                source=document.source_path,
                action=outcome.action,
                chunks=outcome.chunk_count,
            )

        logger.info(
            "ingestion_complete",
            inserted=stats.inserted,
            updated=stats.updated,
            unchanged=stats.unchanged,
            failed=stats.failed,
            chunks_written=stats.chunks_written,
        )
        return stats
