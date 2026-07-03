"""Optional OpenTelemetry tracing.

Tracing activates only when the OTLP endpoint is configured *and* the
``otel`` extra is installed. The service must never fail to start because
a telemetry backend is missing — observability is additive, not a hard
dependency.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from runbook_rag.logging import get_logger

if TYPE_CHECKING:  # pragma: no cover
    from fastapi import FastAPI

logger = get_logger(__name__)


def configure_tracing(app: "FastAPI") -> bool:
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning(
            "otel_disabled",
            reason="OTEL_EXPORTER_OTLP_ENDPOINT is set but the otel extra is not "
            "installed; run `pip install runbook-rag[otel]`",
        )
        return False

    service_name = os.environ.get("OTEL_SERVICE_NAME", "runbook-rag")
    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)

    FastAPIInstrumentor.instrument_app(app)
    HTTPXClientInstrumentor().instrument()
    logger.info("otel_enabled", endpoint=endpoint, service_name=service_name)
    return True
