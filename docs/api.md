# API Reference

Interactive OpenAPI docs are served at `/docs` on a running instance. This
page documents semantics the schema can't express.

Authentication: all `/v1/*` endpoints require `X-API-Key` when
`RAG_API_KEYS` is set. Health endpoints and `/metrics` are always open
(scrapers and probes must not need secrets).

## POST /v1/query

Answer an operational question from the ingested corpus.

```json
// request
{ "question": "How do I force an RDS failover?", "top_k": 5 }
```

```json
// response
{
  "answer": "Run aws rds reboot-db-instance --force-failover ... [1]",
  "grounded": true,
  "degraded": false,
  "citations": [
    {
      "marker": 1,
      "source_path": "databases/postgres-failover.md",
      "title": "PostgreSQL RDS Failover Procedure",
      "heading_path": "PostgreSQL RDS Failover Procedure > Execute",
      "score": 0.032
    }
  ],
  "timings": { "retrieval_ms": 23.4, "generation_ms": 812.9, "total_ms": 836.5 }
}
```

Semantics:

- **`grounded: false`** means the answer carries no validated citation —
  either the model refused (corpus doesn't cover the question) or it
  answered without citing. Clients should visually distinguish ungrounded
  answers; they are not backed by the corpus.
- **`degraded: true`** means the embedding backend failed and retrieval was
  keyword-only. The answer is still real and cited, but semantic recall was
  reduced for this request.
- **`citations[].marker`** maps to the bracketed `[n]` markers inline in
  `answer`. Markers the model invented (no matching retrieved source) are
  stripped before the response is returned.
- **`score`** is an RRF fusion value — meaningful for ordering, not a
  probability.
- **`timings`** separate retrieval from generation so slow responses can be
  attributed to the right dependency.

Errors: `401` (missing/invalid key), `422` (validation: question length
3–2000, top_k 1–20), `500` with a generic message (details go to logs, not
clients).

## POST /v1/search

Retrieval only — no LLM call. The debugging tool for "why didn't it find X".

```json
{ "question": "node disk pressure", "top_k": 10 }
```

Returns the fused chunk list with content, heading paths, and scores.
`top_k` up to 50 here (no prompt-size constraint).

## GET /v1/documents

Lists ingested documents with chunk counts, checksums, and ingestion
timestamps. Answers "is my doc actually in the corpus, and when did it
last change?"

## GET /healthz · GET /readyz

Liveness (process up) and readiness (database reachable — returns 503 when
not, removing the pod from load balancing). Kubernetes probes point here.

## GET /metrics

Prometheus exposition. Key series:

| Metric | Use |
|---|---|
| `rag_queries_total{grounded=}` | Grounded-ratio SLI; alert on falling ratio |
| `rag_stage_duration_seconds{stage=}` | Retrieval vs. generation latency attribution |
| `rag_retrieval_degraded_total` | Embedding-backend failures (should be ~0) |
| `rag_http_request_duration_seconds` | Standard RED metrics per route |
| `rag_ingested_documents_total{action=}` | Ingestion activity and failures |

## Versioning

The API is versioned by path (`/v1`). Response fields are additive within a
version; removals or semantic changes bump the version.
