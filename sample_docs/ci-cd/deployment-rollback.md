---
title: Production Deployment Rollback
service: delivery
owner: platform-team
severity: critical
---

# Production Deployment Rollback

Use this when a deploy correlates with elevated error rate, latency, or a
functional regression. Rolling back is not an admission of failure; it is
the fastest mitigation. Debug from a healthy state.

## Decide fast

Roll back immediately if any of these hold — investigation comes after:

- SLO fast-burn alert (`error budget burn > 14x`) fired within 30 minutes
  of the deploy.
- A previously green synthetic check went red at deploy time.
- The regression affects payments, auth, or data ingestion, regardless of
  magnitude.

Do **not** roll back for: a single noisy pod (delete the pod instead), a
pre-existing alert unrelated to the release, or a config-only issue that a
forward config change fixes faster.

## GitOps rollback (preferred)

Deployments are Argo CD applications tracking `main`. Revert the release
commit — never `kubectl edit` production, drift will be reverted by the
next sync anyway:

```bash
git revert <release-commit> --no-edit
git push origin main
argocd app sync app-production --prune
argocd app wait app-production --health --timeout 300
```

The image tag in the reverted manifest must still exist in the registry.
Retention keeps 90 days of tags; older rollback targets need a rebuild
from the tagged source commit.

## Break-glass rollback

If Git or CI is unavailable and production is burning:

```bash
kubectl rollout undo deployment/<name> -n production
kubectl rollout status deployment/<name> -n production --timeout=300s
```

This creates drift against Git. Announce it in `#deployments`, disable
auto-sync on the Argo application (`argocd app set app-production
--sync-policy none`) until the revert lands in Git, then re-enable sync.

## Database migrations

If the release included a migration, do not blindly roll the code back:

- **Additive migration** (new column/table): code rollback is safe; the
  schema stays ahead, which is fine.
- **Destructive migration** (drop/rename/type change): rolling code back
  against the new schema will crash. Check `schema_migrations` and apply
  the paired `down` migration only if the runbook for that specific
  migration says it is reversible. When in doubt, roll *forward* with a
  hotfix instead.

## Verify

1. Error rate and p95 latency back to pre-deploy baseline (deploy marker
   annotations are on the `app-slo-overview` dashboard).
2. Synthetic checks green for 10 consecutive minutes.
3. Rollback recorded in the incident timeline with the reverted commit SHA.

## After

Reproduce the failure in staging before re-attempting the release. A
release that failed once in production does not get a second attempt on
hope alone.
