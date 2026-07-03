# ADR-0001: PostgreSQL + pgvector over a dedicated vector database

- **Status:** Accepted
- **Date:** 2026-06

## Context

The service needs vector similarity search over document chunks and exact
keyword search over the same corpus. Candidates: a dedicated vector database
(Qdrant, Weaviate, Pinecone), OpenSearch, or PostgreSQL with the pgvector
extension.

The realistic corpus for an internal runbook assistant is small by vector
standards: hundreds of documents, tens of thousands of chunks at the high
end. Query volume is human-driven (on-call engineers), not machine-driven.

## Decision

PostgreSQL 16 with pgvector, using an HNSW index for cosine similarity and a
generated `tsvector` column with a GIN index for full-text search — one
database serving both retrieval legs.

## Consequences

**Positive**

- One stateful system to provision, back up, secure, monitor, and upgrade.
  Terraform for RDS already exists in most organizations; a Qdrant cluster
  is a new operational surface.
- Both search legs are transactionally consistent with the document store —
  no sync pipeline between a source-of-truth DB and a search index, no
  "document deleted but vectors remain" class of bugs. Chunk deletion is a
  foreign-key cascade.
- Hybrid search happens in one engine; the application fuses two ranked
  lists instead of federating two systems.
- HNSW on pgvector comfortably handles this corpus size with
  single-digit-millisecond query latency.

**Negative / accepted trade-offs**

- pgvector lacks advanced vector-DB features: payload-filtered HNSW
  traversal, quantization, multi-tenant collection isolation, horizontal
  sharding of the index. None are needed at this scale.
- Past roughly 5–10M vectors or heavy filtered-search requirements, a
  dedicated engine wins. The `VectorStore` class is the seam: it is the only
  module that speaks SQL, so a Qdrant implementation can be added behind the
  same interface without touching retrieval, generation, or the API
  (tracked in the roadmap).

## Revisit when

- Corpus exceeds ~5M chunks, or
- Retrieval requires metadata-filtered ANN search at scale, or
- Multi-tenant isolation requirements arrive.
