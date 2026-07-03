"""Request/response models for the public API.

Response models are explicit (no ORM/dataclass passthrough) so the wire
contract is versioned deliberately and internal fields can never leak.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000, description="Operational question")
    top_k: int | None = Field(
        default=None, ge=1, le=20, description="Override the configured number of sources"
    )


class CitationOut(BaseModel):
    marker: int
    source_path: str
    title: str
    heading_path: str
    score: float


class SearchResultOut(BaseModel):
    source_path: str
    title: str
    heading_path: str
    content: str
    chunk_index: int
    score: float


class Timings(BaseModel):
    retrieval_ms: float
    generation_ms: float
    total_ms: float


class QueryResponse(BaseModel):
    answer: str
    grounded: bool = Field(
        description="True only when the answer carries validated citations"
    )
    degraded: bool = Field(
        description="True when retrieval fell back to keyword-only search"
    )
    citations: list[CitationOut]
    timings: Timings


class SearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=50)


class SearchResponse(BaseModel):
    results: list[SearchResultOut]
    degraded: bool


class DocumentOut(BaseModel):
    source_path: str
    title: str
    checksum: str
    ingested_at: datetime
    chunk_count: int


class DocumentListResponse(BaseModel):
    documents: list[DocumentOut]
    total: int


class HealthResponse(BaseModel):
    status: str
    version: str
