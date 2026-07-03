# runbook-rag

Citation-backed answers to operational questions, grounded in your team's
runbooks — built and operated like a production service, not a demo.

[![CI](https://github.com/balvanthgandra/runbook-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/balvanthgandra/runbook-rag/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](pyproject.toml)

## The problem

On-call engineers lose the first 20–40 minutes of an incident searching
wikis, stale Confluence pages, and scattered runbooks for a procedure that
exists — somewhere. Keyword search fails on operational phrasing ("pod stuck
terminating" vs. "finalizer deadlock"), and asking an LLM without grounding
produces confident, uncited, occasionally dangerous advice.

`runbook-rag` ingests your operational docs and answers questions **only from
those documents, with citations**. If the corpus doesn't contain the answer,
it says so — an honest "I don't know" beats a hallucinated `kubectl delete`.

```
$ curl -s -X POST localhost:8080/v1/query -H 'Content-Type: application/json' \
    -d '{"question": "How do I see logs of a crashed container in a CrashLoopBackOff pod?"}'

{
  "answer": "Use kubectl logs with the --previous flag ... [1]",
  "grounded": true,
  "citations": [
    {"marker": 1, "source_path": "kubernetes/pod-crashloopbackoff.md",
     "title": "Pod CrashLoopBackOff Triage", "heading_path": "... > First 5 minutes"}
  ],
  "timings": {"retrieval_ms": 23.4, "generation_ms": 812.9, "total_ms": 836.5}
}
```

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion path
        DOCS[Runbooks repo<br/>md / txt / pdf] --> ING[Ingestion CLI / CronJob<br/>load → chunk → embed]
    end

    subgraph PostgreSQL + pgvector
        PG[(chunks<br/>HNSW vector index<br/>GIN tsvector index)]
    end

    subgraph Query path
        Q[POST /v1/query] --> API[FastAPI service]
        API -->|vector leg| PG
        API -->|keyword leg| PG
        API --> RRF[Reciprocal Rank Fusion]
        RRF --> LLM[LLM adapter<br/>OpenAI-compatible / Bedrock]
        LLM --> VAL[Citation validation]
        VAL --> A[Grounded answer + citations]
    end

    ING --> PG
    API -.->|/metrics| PROM[Prometheus] --> GRAF[Grafana]
```

Key design decisions (full rationale in [docs/adr/](docs/adr/)):

- **One Postgres, two search legs.** pgvector (HNSW, cosine) for semantic
  retrieval plus a generated `tsvector` column (GIN) for keyword retrieval —
  no second search engine to run, secure, or keep in sync. ([ADR-0001](docs/adr/0001-pgvector-over-dedicated-vector-db.md))
- **Hybrid retrieval fused by rank, not score.** Vector similarity and
  `ts_rank` live on incomparable scales; Reciprocal Rank Fusion combines
  ranks and needs no per-corpus tuning. The vector leg degrades gracefully
  to keyword-only if the embedding backend is down. ([ADR-0002](docs/adr/0002-hybrid-retrieval-rrf.md))
- **Grounding is verified, not requested.** The prompt demands citations and
  wraps retrieved context as untrusted data (prompt-injection defense), and
  the service *validates* every citation marker against the actual retrieval
  set after generation. Invalid markers are stripped; uncited answers are
  flagged `grounded: false`.
- **Providers behind protocols.** Embeddings and LLMs sit behind small
  interfaces with OpenAI-compatible, Bedrock, and deterministic fake
  implementations — the whole stack runs offline for tests, CI, and
  air-gapped demos. ([ADR-0003](docs/adr/0003-provider-abstraction.md))
- **Read-only API.** Ingestion is a CLI/CronJob with direct database access,
  never an HTTP endpoint. The internet-facing surface cannot mutate the corpus.
- **Structure-aware chunking.** Markdown is split at heading boundaries with
  the full heading path preserved for citations; fenced code blocks are never
  split — half a command is worse than no command.

## Quickstart

### Local, zero external accounts

The stack runs fully offline with deterministic fake providers (keyword
retrieval is fully functional; answers are canned):

```bash
git clone https://github.com/balvanthgandra/runbook-rag && cd runbook-rag
docker compose up -d --build
docker compose exec api runbook-rag-ingest /sample_docs

curl -s localhost:8080/healthz
curl -s -X POST localhost:8080/v1/query -H 'Content-Type: application/json' \
  -d '{"question": "How do I force an RDS failover?"}' | python3 -m json.tool
```

### With real providers

```bash
cp .env.example .env      # set RAG_EMBEDDING_* and RAG_LLM_* (or Bedrock)
docker compose up -d --build
.venv/bin/runbook-rag-ingest path/to/your/runbooks
```

### Observability stack

```bash
docker compose --profile obs up -d
# Grafana:    http://localhost:3000  (dashboard: "runbook-rag — Service Overview")
# Prometheus: http://localhost:9090
```

## Configuration

Everything is environment-driven (prefix `RAG_`); see [.env.example](.env.example)
for the full annotated list. The important ones:

| Variable | Default | Purpose |
|---|---|---|
| `RAG_DATABASE_URL` | localhost DSN | PostgreSQL with pgvector |
| `RAG_EMBEDDING_PROVIDER` | `openai_compatible` | `openai_compatible` (OpenAI, vLLM, Ollama, Azure) or `fake` |
| `RAG_EMBEDDING_DIM` | `1536` | Must match the embedding model; schema is created with it |
| `RAG_LLM_PROVIDER` | `openai_compatible` | `openai_compatible`, `bedrock`, or `fake` |
| `RAG_API_KEYS` | *(empty)* | Comma-separated keys; empty disables auth (local dev only) |
| `RAG_RETRIEVAL_TOP_K` | `5` | Sources handed to the LLM |
| `RAG_CHUNK_MAX_CHARS` | `1600` | Chunk window size |

## Evaluation

Retrieval quality is gated in CI, not vibes-checked. The golden dataset
([evals/golden_set.yaml](evals/golden_set.yaml)) pins operational questions to
the documents that must ground them; the harness scores **retrieval hit rate**,
**citation accuracy**, and **grounded rate**, and exits non-zero below
thresholds:

```bash
runbook-rag-eval --golden-set evals/golden_set.yaml --report evals/reports/latest.json
```

CI runs this with deterministic providers (the keyword leg is fully real), so
a change that breaks chunking, retrieval SQL, fusion, or citation plumbing
fails the build. Semantic retrieval quality is measured with real embedding
providers — methodology in [docs/evaluation.md](docs/evaluation.md).

## Deployment

- **Kubernetes:** Helm chart in [deploy/helm/runbook-rag](deploy/helm/runbook-rag)
  — hardened pod defaults, HPA, ServiceMonitor, optional scheduled ingestion
  from a git repo of runbooks. See [docs/deployment.md](docs/deployment.md).
- **AWS from scratch:** Terraform in [infra/terraform](infra/terraform)
  provisions VPC + EKS + RDS PostgreSQL 16. Cost notes included.
- **Secrets:** never in charts or values — the deployment consumes a
  pre-existing Secret (External Secrets Operator / Sealed Secrets friendly).
  Bedrock uses IRSA, not API keys.

## Security model

- Retrieved documents are treated as **untrusted input**: delimited in the
  prompt, instructions inside them explicitly ignored, citations validated
  post-generation (mitigates indirect prompt injection — OWASP LLM01).
- Read-only HTTP surface; constant-time API-key comparison; secrets held in
  `SecretStr`, absent from logs and `repr`.
- Non-root container with read-only rootfs, dropped capabilities, no
  service-account token; images built from a lockstep multi-stage Dockerfile.
- See [SECURITY.md](SECURITY.md) for reporting and the full threat notes.

## Observability

- **Structured logs** (JSON in production) with request IDs propagated via
  `X-Request-ID`.
- **Prometheus metrics**: per-stage latency histograms (retrieval vs.
  generation), grounded/ungrounded counters, degraded-retrieval counter,
  ingestion outcomes. Dashboard shipped in [dashboards/](dashboards/).
- **OpenTelemetry tracing** activates when `OTEL_EXPORTER_OTLP_ENDPOINT` is
  set and the `otel` extra is installed — never a hard dependency.

## Project layout

```
src/runbook_rag/
├── api/            # FastAPI app, routes, schemas, auth
├── ingestion/      # loader, structure-aware chunker, pipeline, CLI
├── retrieval/      # pgvector store, embeddings, RRF fusion, hybrid retriever
├── generation/     # LLM adapters, prompts, citation-validating answerer
├── evals/          # golden-set evaluation harness + CLI
└── observability/  # Prometheus metrics, optional OTel tracing
deploy/helm/        # Kubernetes chart        infra/terraform/  # AWS environment
evals/              # golden dataset          dashboards/       # Grafana JSON
sample_docs/        # realistic demo corpus   docs/             # ADRs + guides
```

## Development

```bash
make install     # editable install with dev deps
make test        # unit tests (no DB needed)
make lint        # ruff + format check
make typecheck   # mypy --strict
make db-up       # local pgvector only
RAG_TEST_DATABASE_URL=postgresql://runbook:runbook@localhost:5432/runbook_rag make test-integration
```

Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- Streaming responses (SSE) for long answers
- Reranker stage (cross-encoder) between fusion and generation
- Qdrant as an alternative store behind the existing `VectorStore` interface
- Slack integration for in-channel incident queries
- MLflow tracing integration for per-request LLM observability

## License

Apache 2.0 — see [LICENSE](LICENSE).
