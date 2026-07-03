# Evaluation Methodology

RAG systems regress silently: a chunking tweak, a prompt edit, or a model
swap can degrade answer quality with every test still green. This project
treats retrieval quality as a **tested property**, gated in CI like any
other regression.

## What is measured

For every case in [evals/golden_set.yaml](../evals/golden_set.yaml):

| Metric | Question it answers | Failure it catches |
|---|---|---|
| **Retrieval hit rate** | Did any expected source reach the top-k? | Chunking, retrieval SQL, fusion regressions |
| **Citation accuracy** | Of grounded answers, does ≥1 citation point at an expected source? | Prompt/citation plumbing regressions, wrong-document grounding |
| **Grounded rate** | How often is a cited answer produced at all? | Over-refusal (a "safe" prompt change that refuses answerable questions) |
| Keyword pass rate (informational) | Do answers contain required literals (e.g. `--force-failover`)? | Command mangling |

Thresholds live in the golden set file and are **floors**: raise them as
quality improves; never lower them to pass a regression.

## Two evaluation modes

### CI mode (deterministic, free, every push)

Providers are fake; Postgres is real. The keyword retrieval leg is fully
functional, so the pipeline — ingest → chunk → store → hybrid retrieve →
fuse → prompt → cite → validate — is exercised end to end with zero
inference cost and zero flakiness. This gates the *plumbing*.

### Semantic mode (real providers, on demand)

```bash
export RAG_EMBEDDING_PROVIDER=openai_compatible RAG_EMBEDDING_API_KEY=... \
       RAG_EMBEDDING_MODEL=text-embedding-3-small RAG_EMBEDDING_DIM=1536 \
       RAG_LLM_PROVIDER=openai_compatible RAG_LLM_API_KEY=...
runbook-rag-ingest sample_docs
runbook-rag-eval --golden-set evals/golden_set.yaml --report evals/reports/semantic.json
```

Run this before/after changing: the embedding model, chunk sizes, `top_k`,
the system prompt, or the fusion parameters. Compare reports — the JSON
includes per-case retrieved and cited sources for diffing.

Set `MLFLOW_TRACKING_URI` (with the `mlflow` extra installed) to log runs
to MLflow for comparison across experiments.

## Writing good golden cases

- Phrase questions the way an operator types at 3 a.m., not the way the
  document is titled ("pods keep restarting with exit 137" beats
  "CrashLoopBackOff triage procedure").
- Pin `expected_sources` to the document(s) that *must* ground the answer;
  use `must_include` only for literals that would be dangerous to mangle.
- Add a case for every retrieval bug you fix — the golden set is a
  regression corpus, the same way unit tests are.

## Honest limitations

- Groundedness is validated structurally (citations must map to retrieved
  chunks), not semantically — the model could cite the right source while
  paraphrasing it wrongly. An LLM-as-judge pass is a candidate addition,
  with the usual caveats about judge stability.
- The golden set is small and curated; it measures regression, not absolute
  quality. Production quality signals come from the `grounded` ratio metric
  and user feedback on real traffic.
