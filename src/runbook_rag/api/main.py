"""Application factory and lifecycle.

Dependencies (DB pool, embedder, LLM client) are constructed once at
startup and shared via ``app.state``; per-request construction would leak
connections and destroy latency. Failures during startup crash the process
on purpose — a service that cannot reach its database should fail its
readiness checks, not limp.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from runbook_rag.api.routes import health_router, v1_router
from runbook_rag.config import Settings, get_settings
from runbook_rag.generation.answerer import Answerer
from runbook_rag.generation.llm import build_llm
from runbook_rag.logging import configure_logging, get_logger
from runbook_rag.observability import metrics
from runbook_rag.observability.tracing import configure_tracing
from runbook_rag.retrieval.embeddings import build_embedder
from runbook_rag.retrieval.retriever import HybridRetriever
from runbook_rag.retrieval.store import VectorStore

logger = get_logger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    store = await VectorStore.connect(
        settings.database_url,
        embedding_dim=settings.embedding_dim,
        min_size=settings.db_pool_min_size,
        max_size=settings.db_pool_max_size,
    )
    embedder = build_embedder(settings)
    llm = build_llm(settings)

    app.state.store = store
    app.state.retriever = HybridRetriever(store, embedder, settings.retrieval_candidates)
    app.state.answerer = Answerer(llm)
    logger.info(
        "startup_complete",
        embedding_provider=settings.embedding_provider.value,
        llm_provider=settings.llm_provider.value,
        auth_enabled=bool(settings.api_key_set),
    )

    try:
        yield
    finally:
        await embedder.aclose()
        await llm.aclose()
        await store.close()
        logger.info("shutdown_complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    app = FastAPI(
        title="runbook-rag",
        description="Citation-backed answers to operational questions, grounded in your runbooks.",
        version="0.1.0",
        lifespan=_lifespan,
        # Docs stay enabled: the API is read-only and docs carry no secrets.
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.settings = settings

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["X-API-Key", "Content-Type"],
        )

    @app.middleware("http")
    async def observe_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")

        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        metrics.HTTP_REQUESTS.labels(
            method=request.method, route=route_path, status=response.status_code
        ).inc()
        metrics.HTTP_LATENCY.labels(method=request.method, route=route_path).observe(
            time.perf_counter() - started
        )
        response.headers["X-Request-ID"] = request_id
        return response

    app.include_router(health_router)
    app.include_router(v1_router)
    app.mount("/metrics", make_asgi_app())

    configure_tracing(app)
    return app
