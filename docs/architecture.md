# Architecture

For decision rationale, see the [ADRs](adr/). This page describes how the
pieces fit.

## Components

```mermaid
flowchart TB
    subgraph corpus["Corpus governance (out of band)"]
        GIT[Runbooks git repo] -->|clone on schedule| CRON[Ingestion CronJob / CLI]
    end

    CRON -->|chunk + embed + upsert| PG[(PostgreSQL 16<br/>pgvector HNSW + tsvector GIN)]

    subgraph service["runbook-rag service (stateless, HPA)"]
        MW[Middleware<br/>request-id · metrics · auth] --> ROUTES[Routes /v1/*]
        ROUTES --> RET[HybridRetriever]
        RET --> FUSE[RRF fusion]
        FUSE --> ANS[Answerer<br/>prompt build → LLM → citation validation]
    end

    CLIENT[Engineer / Slack bot / UI] -->|POST /v1/query| MW
    RET -->|keyword leg SQL| PG
    RET -->|vector leg SQL| PG
    RET -->|embed question| EMB[Embedding backend<br/>OpenAI-compatible / fake]
    ANS --> LLMB[LLM backend<br/>OpenAI-compatible / Bedrock / fake]

    service -.->|/metrics| PROM[Prometheus]
    service -.->|OTLP optional| OTEL[OTel collector]
    PROM --> GRAF[Grafana dashboard]
```

## Query sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant E as Embedder
    participant P as Postgres
    participant L as LLM

    C->>A: POST /v1/query {question}
    A->>A: auth (constant-time), validate
    par keyword leg
        A->>P: tsquery (OR'd terms, GIN)
        P-->>A: top-20 by ts_rank
    and vector leg
        A->>E: embed(question)
        alt embedder healthy
            E-->>A: vector
            A->>P: HNSW cosine search
            P-->>A: top-20 by similarity
        else embedder down
            E--xA: EmbeddingError
            Note over A: degrade to keyword-only,<br/>count + flag degraded
        end
    end
    A->>A: RRF fusion → top-k chunks
    A->>L: system prompt + delimited context + question
    L-->>A: answer with [n] markers
    A->>A: validate markers against retrieval set
    A-->>C: {answer, citations, grounded, degraded, timings}
```

## Data model

```
documents (id, source_path UNIQUE, title, checksum, metadata jsonb, ingested_at)
    │ 1:N, ON DELETE CASCADE
chunks (id, document_id FK, chunk_index, heading_path, content,
        tsv tsvector GENERATED,          ← GIN index (keyword leg)
        embedding vector(DIM))           ← HNSW cosine index (vector leg)
```

- `checksum` (sha256 of the parsed body) drives idempotent ingestion:
  unchanged documents cost zero embedding calls.
- `heading_path` gives citations section-level precision.
- The vector dimension is fixed at schema creation from
  `RAG_EMBEDDING_DIM`; changing embedding models means a re-ingest into a
  fresh schema — deliberate, because silently mixing embedding spaces
  corrupts retrieval.

## Failure modes and behavior

| Failure | Behavior | Signal |
|---|---|---|
| Embedding backend down | Keyword-only retrieval, answers still cited | `degraded:true`, `rag_retrieval_degraded_total`, warn log |
| LLM backend down | 500 to client (no fabricated answer) | error log with request-id, 5xx rate |
| Postgres down | `/readyz` 503 → pod leaves load balancing | readiness probe, K8s events |
| Corpus lacks the answer | Honest refusal | `grounded:false` counter (also a coverage signal) |
| One bad document in ingestion | Skipped, counted, run continues | `rag_ingested_documents_total{action="failed"}`, `--strict` for CI |
| Question matches nothing | Refusal without an LLM call | `retrieval_hits=0` in logs |

## Scaling notes

- **API**: stateless; HPA on CPU (default 2–6 replicas). Latency is
  dominated by the LLM call, so horizontal scale is about concurrency, not
  speed.
- **Postgres**: read-heavy; a modest instance serves thousands of
  engineers. First lever: read replicas. Corpus ceiling for pgvector is
  millions of chunks (ADR-0001) — far beyond runbook reality.
- **Ingestion**: batch embedding calls; checksum skip makes steady-state
  runs nearly free. Scale-out is unnecessary by design.
