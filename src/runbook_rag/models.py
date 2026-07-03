"""Core domain types shared across ingestion, retrieval, and generation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SourceDocument:
    """A raw document discovered by the loader, before chunking."""

    source_path: str
    title: str
    content: str
    checksum: str
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Chunk:
    """A retrievable unit of a document.

    ``heading_path`` preserves the position in the document outline
    (e.g. ``"Postgres Failover > Verification"``) so answers can cite the
    exact section, not just the file.
    """

    content: str
    chunk_index: int
    heading_path: str = ""


@dataclass(frozen=True)
class SearchResult:
    """A chunk returned by a retrieval leg or by fusion, with provenance."""

    chunk_id: str
    document_id: str
    source_path: str
    title: str
    heading_path: str
    content: str
    chunk_index: int
    score: float


@dataclass(frozen=True)
class Citation:
    """Maps an inline citation marker in the answer back to its source."""

    marker: int
    source_path: str
    title: str
    heading_path: str
    score: float


@dataclass(frozen=True)
class Answer:
    """A generated answer with its supporting evidence."""

    text: str
    citations: tuple[Citation, ...]
    grounded: bool
    results: tuple[SearchResult, ...]
