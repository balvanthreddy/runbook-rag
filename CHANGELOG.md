# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-07-03

Initial release.

### Added

- Hybrid retrieval over PostgreSQL + pgvector: HNSW cosine search fused
  with full-text keyword search via Reciprocal Rank Fusion; graceful
  keyword-only degradation when the embedding backend is unavailable.
- Structure-aware markdown chunking: heading-path metadata for precise
  citations, fenced code blocks never split, paragraph packing with overlap.
- Citation-validated generation: prompt-injection-hardened prompt, post-hoc
  marker validation, explicit `grounded` flag on every answer.
- Provider abstraction: OpenAI-compatible endpoints (OpenAI, vLLM, Ollama,
  Azure), Amazon Bedrock (Converse API, AWS credential chain), and
  deterministic offline fakes for tests and demos.
- Read-only FastAPI service: `/v1/query`, `/v1/search`, `/v1/documents`,
  health/readiness probes, optional API-key auth.
- Checksum-aware ingestion CLI with per-document failure isolation.
- Golden-set evaluation harness gating retrieval hit rate, citation
  accuracy, and grounded rate in CI; optional MLflow logging.
- Observability: structured JSON logs with request IDs, Prometheus metrics
  (stage latencies, grounding ratio, degraded retrievals), optional
  OpenTelemetry tracing, Grafana dashboard.
- Deployment: multi-stage Docker image, docker-compose stack with
  observability profile, hardened Helm chart with optional git-sync
  ingestion CronJob, Terraform for AWS (VPC + EKS + RDS).
- CI/CD: lint/type/test matrix, integration tests against pgvector,
  coverage gate, eval gate, image build, Helm lint, Terraform validate;
  release workflow publishing semver images to GHCR.

[Unreleased]: https://github.com/balvanthgandra/runbook-rag/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/balvanthgandra/runbook-rag/releases/tag/v0.1.0
