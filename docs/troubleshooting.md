# Troubleshooting

Symptoms first, ordered by how often they actually happen.

## Startup

### Pod CrashLoops with `expected str, bytes or os.PathLike` / connection refused

`RAG_DATABASE_URL` is missing or wrong. Verify the secret exists and is
mounted:

```bash
kubectl get secret runbook-rag-secrets -n <ns> -o jsonpath='{.data}' | jq keys
kubectl logs deploy/runbook-rag -n <ns> | head -20
```

### `extension "vector" is not available`

The Postgres instance doesn't ship pgvector. Use `pgvector/pgvector:pg16`
locally, RDS PostgreSQL 15+, or install the extension package on
self-managed Postgres. The app runs `CREATE EXTENSION IF NOT EXISTS vector`
at startup and needs the extension files present (and, on first run,
sufficient privileges to create it — run it once as an admin if the app
user is restricted).

### `permission denied to create extension`

Either pre-create the extension as a superuser
(`CREATE EXTENSION vector;` in the target database) or grant the app user
temporary rights for first boot.

## Ingestion

### `Backend returned dimension X, expected Y`

`RAG_EMBEDDING_DIM` doesn't match the model. Fix the config — and note the
schema's vector column was created with the configured dimension. If you
change models/dimensions, you must drop the `chunks`/`documents` tables (or
use a fresh database) and re-ingest.

### Everything reports `unchanged` but I edited the docs

Checksums compare the *parsed body* (front matter excluded). If only front
matter changed, content checksums legitimately match. Touch the body or
delete the document row to force re-ingestion.

### A document fails with `produced no chunks`

The file is empty after front-matter stripping, or contains only headings.
The pipeline isolates the failure (other documents still ingest); fix or
remove the file. `--strict` makes CI fail on any such document.

## Query quality

### Answers say "I don't know" for things that are documented

Debug retrieval first — it is almost always retrieval:

```bash
curl -s -X POST localhost:8080/v1/search -H 'Content-Type: application/json' \
  -H "X-API-Key: $KEY" -d '{"question": "<the failing question>", "top_k": 10}' | jq
```

- Expected doc absent → check it was ingested (`GET /v1/documents`), then
  chunking (is the relevant content buried in a huge fenced block?).
- Expected doc present but low → the question may need distinctive terms;
  consider raising `top_k` for the query, or add the case to the golden set
  and iterate on chunking.

### `degraded: true` on responses

The embedding backend is failing; retrieval fell back to keyword-only.
Check `rag_retrieval_degraded_total` in Prometheus and the API logs for
`vector_leg_degraded` with the underlying error (rate limit, auth, DNS).

### Answers cite the wrong section of the right document

Look at `heading_path` in the citations. If chunks are too large, multiple
procedures share a chunk — lower `RAG_CHUNK_MAX_CHARS` and re-ingest.

## Performance

### p95 latency is high

Check the stage histograms (`rag_stage_duration_seconds`) — they exist to
answer exactly this:

- **generation** dominates (typical): the LLM is slow. Use a smaller/faster
  model, reduce `RAG_LLM_MAX_TOKENS`, or reduce `top_k` (smaller prompt).
- **retrieval** dominates: check Postgres. The HNSW index exists?
  (`\di+ chunks_embedding_idx`). Connection pool exhausted?
  (`db_pool_max_size` vs. concurrent load).

### 401 responses after enabling auth

Keys are compared exactly (constant-time). Whitespace in the secret is the
usual culprit: `kubectl get secret ... | base64 -d | xxd | tail -2`.

## Evaluation

### CI eval fails after my change

Read the uploaded `eval-report.json` artifact — per-case `retrieved_sources`
vs. expected shows whether retrieval or citation plumbing regressed. Fix
the regression; do not lower thresholds to make it pass.

### Eval passes in CI but real-world quality feels worse

CI uses fake embeddings (keyword leg only). Semantic regressions need the
eval run with your real embedding provider — see
[docs/evaluation.md](evaluation.md).
