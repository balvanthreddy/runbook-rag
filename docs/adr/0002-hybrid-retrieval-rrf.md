# ADR-0002: Hybrid retrieval fused with Reciprocal Rank Fusion

- **Status:** Accepted
- **Date:** 2026-06

## Context

Runbook queries mix two retrieval modes:

- **Semantic**: "pods keep dying after deploy" should find the
  CrashLoopBackOff runbook even with zero keyword overlap.
- **Exact**: "`--force-failover`", error codes, and flag names must match
  literally — embedding models routinely mangle rare technical tokens.

Pure vector search misses exact operational tokens; pure keyword search
misses paraphrases. Both legs are needed. The question is how to combine
two ranked lists whose scores are incomparable (cosine similarity in
[0,1] vs. unbounded `ts_rank`).

## Decision

Run both legs concurrently and fuse with **Reciprocal Rank Fusion**:
`score(d) = Σ 1/(k + rank_i(d))` with the standard `k = 60`.

Two supporting decisions:

1. **Keyword leg uses OR semantics.** `websearch_to_tsquery` ANDs plain
   terms, so a full natural-language question rarely matches any chunk.
   Question terms are tokenized and OR'd; `ts_rank` rewards chunks matching
   more terms, and fusion handles precision.
2. **Graceful degradation.** If the embedding backend fails, retrieval
   returns keyword-only results, flags the response `degraded: true`, and
   increments a Prometheus counter. An on-call engineer with a broken
   embedding provider still gets real, cited documentation.

## Alternatives considered

- **Weighted score mixing** (`α·cosine + β·ts_rank`): requires normalizing
  incomparable scales and tuning weights per corpus; silently rots as the
  corpus changes.
- **Vector-only with better embeddings**: still fails on rare exact tokens
  (flags, error codes) which are precisely what operators search for.
- **Cross-encoder reranking**: complementary, not alternative — planned as
  a later stage on top of fused candidates (roadmap).

## Consequences

- No tuning parameters beyond `k`, which is deliberately left at the
  literature default; the eval harness gates any future change.
- Fused scores are RRF values, not similarities — the API documents `score`
  as a relative ranking signal, not a probability.
- Both legs fetch `RAG_RETRIEVAL_CANDIDATES` (default 20) before fusion
  trims to `top_k`, so a document ranked moderately in both legs can still
  win — the property that makes hybrid retrieval work.
