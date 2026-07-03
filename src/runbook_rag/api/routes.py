"""HTTP routes.

The API is deliberately read-only: ingestion runs as a CLI/job with direct
database access, not through the service. That keeps the internet-facing
surface small and makes write access a deployment-time capability instead
of a runtime one.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Response, status

from runbook_rag import __version__
from runbook_rag.api import schemas
from runbook_rag.api.dependencies import (
    get_answerer,
    get_app_settings,
    get_retriever,
    get_store,
    require_api_key,
)
from runbook_rag.config import Settings
from runbook_rag.generation.answerer import Answerer
from runbook_rag.logging import get_logger
from runbook_rag.observability import metrics
from runbook_rag.retrieval.retriever import HybridRetriever
from runbook_rag.retrieval.store import VectorStore

logger = get_logger(__name__)

health_router = APIRouter(tags=["health"])
v1_router = APIRouter(prefix="/v1", tags=["v1"], dependencies=[Depends(require_api_key)])


@health_router.get("/healthz", response_model=schemas.HealthResponse)
async def healthz() -> schemas.HealthResponse:
    """Liveness: the process is up and serving."""
    return schemas.HealthResponse(status="ok", version=__version__)


@health_router.get("/readyz", response_model=schemas.HealthResponse)
async def readyz(
    response: Response, store: VectorStore = Depends(get_store)
) -> schemas.HealthResponse:
    """Readiness: dependencies are reachable; fail => drop from load balancing."""
    try:
        await store.ping()
    except Exception as exc:
        logger.warning("readiness_failed", error=str(exc))
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return schemas.HealthResponse(status="database unavailable", version=__version__)
    return schemas.HealthResponse(status="ok", version=__version__)


@v1_router.post("/query", response_model=schemas.QueryResponse)
async def query(
    body: schemas.QueryRequest,
    settings: Settings = Depends(get_app_settings),
    retriever: HybridRetriever = Depends(get_retriever),
    answerer: Answerer = Depends(get_answerer),
) -> schemas.QueryResponse:
    """Answer an operational question with citations."""
    top_k = body.top_k or settings.retrieval_top_k
    started = time.perf_counter()

    results, degraded = await retriever.retrieve(body.question, top_k)
    retrieval_ms = (time.perf_counter() - started) * 1000
    metrics.STAGE_LATENCY.labels(stage="retrieval").observe(retrieval_ms / 1000)
    if degraded:
        metrics.RETRIEVAL_DEGRADED.inc()

    generation_started = time.perf_counter()
    answer = await answerer.answer(body.question, results)
    generation_ms = (time.perf_counter() - generation_started) * 1000
    metrics.STAGE_LATENCY.labels(stage="generation").observe(generation_ms / 1000)
    metrics.QUERIES.labels(grounded=str(answer.grounded).lower()).inc()

    logger.info(
        "query_answered",
        grounded=answer.grounded,
        degraded=degraded,
        citations=len(answer.citations),
        retrieval_ms=round(retrieval_ms, 1),
        generation_ms=round(generation_ms, 1),
    )

    return schemas.QueryResponse(
        answer=answer.text,
        grounded=answer.grounded,
        degraded=degraded,
        citations=[
            schemas.CitationOut(
                marker=c.marker,
                source_path=c.source_path,
                title=c.title,
                heading_path=c.heading_path,
                score=c.score,
            )
            for c in answer.citations
        ],
        timings=schemas.Timings(
            retrieval_ms=round(retrieval_ms, 1),
            generation_ms=round(generation_ms, 1),
            total_ms=round((time.perf_counter() - started) * 1000, 1),
        ),
    )


@v1_router.post("/search", response_model=schemas.SearchResponse)
async def search(
    body: schemas.SearchRequest,
    settings: Settings = Depends(get_app_settings),
    retriever: HybridRetriever = Depends(get_retriever),
) -> schemas.SearchResponse:
    """Retrieval only — no generation. Useful for debugging relevance."""
    top_k = body.top_k or settings.retrieval_top_k
    results, degraded = await retriever.retrieve(body.question, top_k)
    return schemas.SearchResponse(
        results=[
            schemas.SearchResultOut(
                source_path=r.source_path,
                title=r.title,
                heading_path=r.heading_path,
                content=r.content,
                chunk_index=r.chunk_index,
                score=r.score,
            )
            for r in results
        ],
        degraded=degraded,
    )


@v1_router.get("/documents", response_model=schemas.DocumentListResponse)
async def list_documents(
    store: VectorStore = Depends(get_store),
) -> schemas.DocumentListResponse:
    """List ingested documents and their chunk counts."""
    documents = await store.list_documents()
    return schemas.DocumentListResponse(
        documents=[schemas.DocumentOut(**doc) for doc in documents],  # type: ignore[arg-type]
        total=len(documents),
    )
