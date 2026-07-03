# Security Policy

## Reporting a vulnerability

Please report vulnerabilities privately via GitHub Security Advisories
("Report a vulnerability" on the Security tab) rather than public issues.
You can expect an acknowledgment within a few days. Please include a
reproduction and your assessment of impact.

## Supported versions

The latest minor release receives security fixes.

## Threat model summary

Deployers should understand these boundaries before exposing the service:

**Corpus integrity is the primary trust boundary.** Documents are retrieved
verbatim into LLM prompts and their content is shown to engineers during
incidents. A malicious document is both an indirect prompt-injection vector
(OWASP LLM01) and an operational hazard. Mitigations in this codebase:

- The HTTP API is read-only; the only write paths are database credentials
  or the ingestion job's git source (ADR-0004). Protect that git repo with
  branch review.
- Retrieved content is delimited as untrusted data in the prompt, with
  explicit instructions to ignore embedded commands.
- Citations are validated post-generation against the actual retrieval set;
  invented markers are stripped and uncited answers flagged `grounded: false`.

**Residual risks deployers own:**

- Prompt-injection defenses are mitigations, not guarantees — a
  sufficiently adversarial document may still influence answers. Treat the
  runbooks repository with the same review rigor as production code.
- The service returns document content to any caller with a valid API key.
  Scope who receives keys; put an authenticating proxy in front for SSO.
- API keys in `RAG_API_KEYS` are a shared-secret mechanism suited to
  service-to-service and small-team use, not per-user identity. Empty
  `RAG_API_KEYS` disables auth and is acceptable only for local development.

**Implementation notes:** constant-time key comparison; secrets typed as
`SecretStr` (absent from logs/repr); SQL fully parameterized; non-root
read-only container; no secrets in Helm values; Bedrock via the AWS
credential chain instead of static keys.
