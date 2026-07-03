## What & why

<!-- What does this change, and what problem motivates it? Link the issue. -->

## How

<!-- Anything a reviewer should know about the approach. Call out trade-offs. -->

## Testing

- [ ] Unit tests added/updated
- [ ] Integration tests added/updated (if the change touches store/API paths)
- [ ] Golden-set case added (if the change affects retrieval or generation quality)
- [ ] `make lint typecheck test` passes locally

## Checklist

- [ ] No new base dependencies (optional integrations go behind extras)
- [ ] Docs updated (README / docs/ / ADR if this is an architectural change)
- [ ] No secrets, keys, or internal hostnames in code, tests, or fixtures
- [ ] Eval thresholds unchanged (or the PR explains why they legitimately move)
