# ADR-0004: Read-only HTTP API; ingestion as an out-of-band job

- **Status:** Accepted
- **Date:** 2026-06

## Context

Documents must get into the store somehow. The obvious design is a
`POST /v1/documents` endpoint. The service, however, is designed to face
engineers across an organization (potentially through an ingress), and its
answers are trusted during incidents — corpus integrity is the security
boundary that matters most. A poisoned runbook is an indirect
prompt-injection vector (OWASP LLM01) *and* a direct operational hazard:
an engineer following a malicious "fix" at 3 a.m.

## Decision

The HTTP API exposes no write operations. Ingestion runs as a CLI
(`runbook-rag-ingest`) with direct database credentials — locally, in CI,
or as a Kubernetes CronJob that clones a git repository of runbooks.

## Consequences

- **Write access is a deployment-time capability, not a runtime one.** To
  change the corpus you need either database credentials or a merge into
  the runbooks git repo — both already governed by existing review and
  access controls. Git history *is* the corpus audit log.
- The API's blast radius under credential compromise is read-only:
  disclosure of internal documentation, but no corpus tampering.
- The API service account needs only SELECT on the retrieval tables in a
  hardened deployment.
- Trade-off: no self-service uploads through the UI/API. For an internal
  ops tool this is the correct default; a future authenticated admin write
  path would be a separate service with its own authorization model, not a
  route added to this one.
