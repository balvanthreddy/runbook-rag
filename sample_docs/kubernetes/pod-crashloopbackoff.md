---
title: Pod CrashLoopBackOff Triage
service: kubernetes
owner: platform-team
severity: common
---

# Pod CrashLoopBackOff Triage

A pod in `CrashLoopBackOff` is starting, exiting abnormally, and being
restarted with exponential backoff (10s, 20s, 40s... capped at 5m). The pod
is not broken by the backoff — the backoff is the symptom.

## First 5 minutes

Identify the failing container and its last exit reason:

```bash
kubectl get pod <pod> -n <ns> -o wide
kubectl describe pod <pod> -n <ns> | sed -n '/Last State/,/Restart Count/p'
kubectl logs <pod> -n <ns> --previous --tail=100
```

Always use `--previous`. The current container may have no logs yet because
it just restarted.

## Common causes and fixes

### Exit code 1 — application error

The app itself is failing. Check the previous logs for a stack trace.
Typical culprits: missing environment variable, unreachable dependency,
bad config rendered into the ConfigMap. Compare against the last deploy:

```bash
kubectl rollout history deployment/<name> -n <ns>
kubectl diff -f rendered-manifest.yaml
```

If the previous release was healthy, roll back first, debug second:

```bash
kubectl rollout undo deployment/<name> -n <ns>
```

### Exit code 137 — OOMKilled

The container exceeded its memory limit. Confirm with:

```bash
kubectl describe pod <pod> -n <ns> | grep -A2 "Last State"
```

`Reason: OOMKilled` means the limit is too low or the app is leaking.
Short-term: raise `resources.limits.memory` by 50% and watch the trend in
Grafana (dashboard: `k8s-pod-resources`). Long-term: profile the service.
Do not remove the limit entirely — an unbounded pod can take down the node.

### Exit code 127 / 126 — bad command

`command` or `entrypoint` references a binary that does not exist in the
image. Almost always a bad image tag or a Dockerfile change that moved the
binary. Verify the image digest matches what CI built.

### CreateContainerConfigError before the crash loop

A referenced ConfigMap or Secret is missing:

```bash
kubectl get events -n <ns> --field-selector involvedObject.name=<pod>
```

Create the missing object or fix the reference; the pod recovers on its own.

## Liveness probe failures masquerading as crashes

If `describe` shows `Liveness probe failed` immediately before each restart,
the app may be healthy but slow to start. Raise `initialDelaySeconds` or
switch to a `startupProbe`. Killing a slow-starting app on a tight liveness
probe is a self-inflicted crash loop.

## Escalation

If the workload is customer-facing and no rollback target is healthy, page
the service owner listed in the deployment's `annotations.owner` field and
open an incident channel. Do not scale the deployment to zero without the
owner's sign-off — some consumers treat empty endpoints as hard failures.
