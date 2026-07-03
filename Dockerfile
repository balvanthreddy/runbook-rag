# Build stage: compile wheels once so the runtime stage needs no toolchain.
FROM python:3.12-slim AS build

WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
RUN pip install --no-cache-dir build && python -m build --wheel

# Runtime stage: minimal surface, non-root, no compilers, no pip cache.
FROM python:3.12-slim

# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=build /build/dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl

USER app
EXPOSE 8080

# Liveness for docker-compose; Kubernetes uses its own probes.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD curl -sf http://localhost:8080/healthz || exit 1

ENTRYPOINT ["uvicorn", "runbook_rag.api.main:create_app", "--factory", \
    "--host", "0.0.0.0", "--port", "8080"]
