# ADR-0003: Embeddings and LLMs behind provider protocols with a fake implementation

- **Status:** Accepted
- **Date:** 2026-06

## Context

The service calls two external AI dependencies: an embedding model and a
chat model. Vendor SDKs (openai, boto3, google-genai) each impose their own
types, retries, and auth models. Meanwhile tests, CI, and demos need to run
without network access or paid accounts, and enterprises increasingly
self-host inference (vLLM) behind OpenAI-compatible endpoints.

## Decision

Two small `Protocol` interfaces — `Embedder.embed(texts)` and
`LLMClient.complete(system, user)` — with three implementations each,
selected by configuration:

- `openai_compatible`: plain `httpx` against the de-facto standard wire
  format. Covers OpenAI, Azure OpenAI, vLLM, Ollama, LiteLLM, and most
  gateways with one code path and zero vendor SDKs.
- `bedrock` (LLM only): boto3 Converse API using the standard AWS
  credential chain — IRSA in EKS, no API keys in application config.
  Imported lazily; an optional extra, not a base dependency.
- `fake`: deterministic, offline. Hash-based embeddings and a canned
  grounded-looking completion that exercises the citation pipeline.

## Why the fake provider is a first-class citizen

- **CI determinism**: integration tests and the golden-set eval run with
  real Postgres and real retrieval SQL but fake AI providers. Failures
  always mean *our* code broke, never "the API was flaky today."
- **Cost**: the full CI pipeline costs zero inference dollars.
- **The keyword leg keeps fake mode honest**: hybrid retrieval's tsvector
  leg is fully real under fake embeddings, so end-to-end behavior (ingest →
  retrieve → cite) remains meaningful offline.

## Consequences

- No streaming yet: the protocol returns a complete string. SSE streaming
  will extend the protocol (roadmap) rather than leak vendor streaming
  types into the answerer.
- Provider errors are wrapped in `EmbeddingError`/`LLMError`, so callers
  implement degradation policy (ADR-0002) against stable exception types.
- Adding a provider (e.g., Google) is one file implementing one protocol
  plus a config enum value — no changes to retrieval, generation, or API.
