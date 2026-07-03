---
title: Node DiskPressure Response
service: kubernetes
owner: platform-team
severity: high
---

# Node DiskPressure Response

When the kubelet reports `DiskPressure`, it begins evicting pods to reclaim
space. Evictions cascade quickly: evicted pods reschedule onto other nodes
and can push *those* nodes into pressure. Treat one DiskPressure alert as a
fleet problem until proven otherwise.

## Confirm and scope

```bash
kubectl get nodes -o wide | grep -i pressure
kubectl describe node <node> | sed -n '/Conditions/,/Addresses/p'
kubectl get events --field-selector reason=Evicted -A --sort-by=.lastTimestamp | tail -20
```

Check whether one node or many are affected before touching anything.

## Reclaim space safely

SSH to the node (or use a debug pod) and find what is consuming the disk:

```bash
kubectl debug node/<node> -it --image=busybox -- sh
du -shx /var/lib/containerd /var/log/pods /var/lib/kubelet 2>/dev/null
```

In order of preference:

1. **Prune unused images** — usually the biggest win:
   `crictl rmi --prune`
2. **Rotate oversized container logs.** A single chatty pod can write
   gigabytes; find it with `du -sh /var/log/pods/* | sort -rh | head`.
   Fix the pod's log volume at the source afterwards.
3. **Clear completed jobs' pods** if the TTL controller is not enabled:
   `kubectl delete pods -A --field-selector=status.phase=Succeeded`

Never delete directories under `/var/lib/kubelet/pods` by hand while the
kubelet is running — you will orphan volume mounts.

## If the node cannot be recovered

Cordon and drain it so workloads move deliberately instead of by eviction:

```bash
kubectl cordon <node>
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --grace-period=120
```

For managed node groups, terminate the instance after draining and let the
ASG replace it. Replacement is cheaper than archaeology.

## Prevent recurrence

- Set `imageGCHighThresholdPercent` (default 85) lower on small root volumes.
- Enforce `ephemeral-storage` requests/limits in the LimitRange for every
  namespace; unbounded scratch usage is the top cause of repeat incidents.
- Alert at 75% disk usage (`node_filesystem_avail_bytes`) — DiskPressure at
  85% is already an emergency, not a warning.
