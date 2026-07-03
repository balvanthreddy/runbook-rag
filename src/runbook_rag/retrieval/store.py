"""PostgreSQL + pgvector storage layer.

One database serves both retrieval legs: pgvector (HNSW, cosine) for
semantic search and a generated ``tsvector`` column (GIN) for keyword
search. Keeping both in Postgres avoids running and synchronizing a
separate search engine at this scale — see ADR-0001.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import asyncpg

from runbook_rag.logging import get_logger
from runbook_rag.models import Chunk, SearchResult

logger = get_logger(__name__)

_SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_path TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    checksum    TEXT NOT NULL,
    metadata    JSONB NOT NULL DEFAULT '{{}}'::jsonb,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index  INT NOT NULL,
    heading_path TEXT NOT NULL DEFAULT '',
    content      TEXT NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding    vector({dim}) NOT NULL,
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_embedding_idx
    ON chunks USING hnsw (embedding vector_cosine_ops);
"""

_RESULT_COLUMNS = """
    c.id AS chunk_id,
    c.document_id,
    d.source_path,
    d.title,
    c.heading_path,
    c.content,
    c.chunk_index
"""


@dataclass(frozen=True)
class IngestOutcome:
    """What happened to one document during ingestion."""

    source_path: str
    action: str  # "inserted" | "updated" | "unchanged"
    chunk_count: int


def _to_pgvector(vector: list[float]) -> str:
    return "[" + ",".join(f"{v:.8f}" for v in vector) + "]"


_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]+")


def build_or_query(text: str) -> str:
    """Convert a natural-language question into an OR'd websearch query.

    ``websearch_to_tsquery`` ANDs plain terms, so a long question like
    "how do I see the logs of a crashed container" only matches chunks
    containing *every* non-stopword — usually none. Questions are recall
    queries: OR the terms and let ``ts_rank`` (more matched terms → higher
    rank) plus RRF fusion handle precision.
    """
    words = _WORD_RE.findall(text)
    return " OR ".join(dict.fromkeys(words))  # dedupe, keep order


class VectorStore:
    """Async storage API used by ingestion and retrieval."""

    def __init__(self, pool: asyncpg.Pool, embedding_dim: int) -> None:
        self._pool = pool
        self._dim = embedding_dim

    @classmethod
    async def connect(
        cls,
        dsn: str,
        embedding_dim: int,
        min_size: int = 2,
        max_size: int = 10,
    ) -> VectorStore:
        pool = await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size)
        store = cls(pool, embedding_dim)
        await store._ensure_schema()
        return store

    async def _ensure_schema(self) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(_SCHEMA.format(dim=self._dim))
        logger.debug("schema_ready", embedding_dim=self._dim)

    async def close(self) -> None:
        await self._pool.close()

    async def ping(self) -> bool:
        async with self._pool.acquire() as conn:
            return bool(await conn.fetchval("SELECT 1"))

    # --- ingestion -----------------------------------------------------

    async def get_checksum(self, source_path: str) -> str | None:
        async with self._pool.acquire() as conn:
            checksum = await conn.fetchval(
                "SELECT checksum FROM documents WHERE source_path = $1", source_path
            )
        return str(checksum) if checksum is not None else None

    async def upsert_document(
        self,
        source_path: str,
        title: str,
        checksum: str,
        metadata: dict[str, str],
        chunks: list[Chunk],
        embeddings: list[list[float]],
    ) -> IngestOutcome:
        """Atomically replace a document and all of its chunks.

        Replace-not-merge keeps the store consistent when a document shrinks:
        stale chunks from a longer previous version can never survive.
        """
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must be the same length")

        async with self._pool.acquire() as conn, conn.transaction():
            existing = await conn.fetchrow(
                "SELECT id, checksum FROM documents WHERE source_path = $1 FOR UPDATE",
                source_path,
            )
            if existing and existing["checksum"] == checksum:
                return IngestOutcome(source_path, "unchanged", 0)

            if existing:
                await conn.execute("DELETE FROM chunks WHERE document_id = $1", existing["id"])
                await conn.execute(
                    """UPDATE documents
                       SET title = $2, checksum = $3, metadata = $4::jsonb, ingested_at = now()
                       WHERE id = $1""",
                    existing["id"],
                    title,
                    checksum,
                    json.dumps(metadata),
                )
                document_id = existing["id"]
                action = "updated"
            else:
                document_id = await conn.fetchval(
                    """INSERT INTO documents (source_path, title, checksum, metadata)
                       VALUES ($1, $2, $3, $4::jsonb) RETURNING id""",
                    source_path,
                    title,
                    checksum,
                    json.dumps(metadata),
                )
                action = "inserted"

            await conn.executemany(
                """INSERT INTO chunks (document_id, chunk_index, heading_path, content, embedding)
                   VALUES ($1, $2, $3, $4, $5::vector)""",
                [
                    (
                        document_id,
                        chunk.chunk_index,
                        chunk.heading_path,
                        chunk.content,
                        _to_pgvector(embedding),
                    )
                    for chunk, embedding in zip(chunks, embeddings, strict=True)
                ],
            )

        return IngestOutcome(source_path, action, len(chunks))

    async def delete_document(self, source_path: str) -> bool:
        async with self._pool.acquire() as conn:
            result = await conn.execute("DELETE FROM documents WHERE source_path = $1", source_path)
        return bool(result.endswith("1"))

    # --- retrieval -----------------------------------------------------

    async def vector_search(self, embedding: list[float], limit: int) -> list[SearchResult]:
        # The only interpolation is a module-level constant column list;
        # every user-controlled value is bound as a parameter.
        query = f"""
            SELECT {_RESULT_COLUMNS},
                   1 - (c.embedding <=> $1::vector) AS score
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            ORDER BY c.embedding <=> $1::vector
            LIMIT $2
        """  # noqa: S608
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, _to_pgvector(embedding), limit)
        return [self._row_to_result(row) for row in rows]

    async def keyword_search(self, text: str, limit: int) -> list[SearchResult]:
        ts_query = build_or_query(text)
        if not ts_query:
            return []
        query = f"""
            SELECT {_RESULT_COLUMNS},
                   ts_rank(c.tsv, websearch_to_tsquery('english', $1)) AS score
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE c.tsv @@ websearch_to_tsquery('english', $1)
            ORDER BY score DESC
            LIMIT $2
        """  # noqa: S608
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(query, ts_query, limit)
        return [self._row_to_result(row) for row in rows]

    async def list_documents(self) -> list[dict[str, object]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT d.source_path, d.title, d.checksum, d.ingested_at,
                          count(c.id) AS chunk_count
                   FROM documents d
                   LEFT JOIN chunks c ON c.document_id = d.id
                   GROUP BY d.id
                   ORDER BY d.source_path"""
            )
        return [dict(row) for row in rows]

    @staticmethod
    def _row_to_result(row: asyncpg.Record) -> SearchResult:
        return SearchResult(
            chunk_id=str(row["chunk_id"]),
            document_id=str(row["document_id"]),
            source_path=row["source_path"],
            title=row["title"],
            heading_path=row["heading_path"],
            content=row["content"],
            chunk_index=row["chunk_index"],
            score=float(row["score"]),
        )
