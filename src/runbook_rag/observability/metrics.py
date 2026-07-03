"""Prometheus metrics.

Metric names follow the ``rag_`` prefix convention so dashboards and
alerts can select this service unambiguously. Stage-level histograms
(retrieval vs. generation) exist because end-to-end latency alone cannot
tell you *which* dependency is slow during an incident.
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "rag_http_requests_total",
    "HTTP requests processed",
    labelnames=("method", "route", "status"),
)

HTTP_LATENCY = Histogram(
    "rag_http_request_duration_seconds",
    "HTTP request latency",
    labelnames=("method", "route"),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)

QUERIES = Counter(
    "rag_queries_total",
    "Answered queries by grounding outcome",
    labelnames=("grounded",),
)

RETRIEVAL_DEGRADED = Counter(
    "rag_retrieval_degraded_total",
    "Queries served keyword-only because the embedding backend failed",
)

STAGE_LATENCY = Histogram(
    "rag_stage_duration_seconds",
    "Latency of individual query stages",
    labelnames=("stage",),  # retrieval | generation
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)

INGESTED_DOCUMENTS = Counter(
    "rag_ingested_documents_total",
    "Documents processed during ingestion runs",
    labelnames=("action",),  # inserted | updated | unchanged | failed
)
