# Contributing

Thanks for considering a contribution. This project values small, reviewed,
tested changes over large drops.

## Development setup

```bash
git clone https://github.com/balvanthgandra/runbook-rag && cd runbook-rag
python3 -m venv .venv && source .venv/bin/activate
make install                 # editable install with dev deps
make test                    # unit tests — no database needed
```

For integration tests:

```bash
make db-up
export RAG_TEST_DATABASE_URL=postgresql://runbook:runbook@localhost:5432/runbook_rag
make test-integration
```

## Before opening a PR

All of these run in CI; save yourself a round trip:

```bash
make lint typecheck test
```

- **Tests accompany behavior changes.** A retrieval or chunking change
  should usually add a golden-set case too (see docs/evaluation.md).
- **No new base dependencies without discussion** — optional integrations
  go behind extras (see `bedrock`, `otel`, `mlflow` in pyproject.toml).
- **Never lower eval thresholds to make CI pass.** If your change trades
  quality for something, make that case explicitly in the PR.
- Follow the existing commit style: conventional prefixes
  (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `build:`, `chore:`), body
  explaining *why* when it isn't obvious.

## Architecture changes

Significant design changes need an ADR in `docs/adr/` (copy the format of
the existing ones: Context / Decision / Consequences). Open an issue first
for anything that touches the retrieval pipeline, the security model, or
the public API.

## Reporting bugs / requesting features

Use the issue templates. For retrieval-quality issues, include the output
of `POST /v1/search` for the failing question — it localizes the problem
immediately.

## Security issues

Do **not** open a public issue — see [SECURITY.md](SECURITY.md).
