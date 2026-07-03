---
title: PostgreSQL RDS Failover Procedure
service: postgres
owner: data-platform
severity: critical
---

# PostgreSQL RDS Failover Procedure

Applies to the Multi-AZ RDS PostgreSQL instances (`prod-app-db`,
`prod-analytics-db`). RDS performs automatic failover for infrastructure
faults, but manual failover is required for AZ evacuation, forced
maintenance, or a wedged primary that still passes health checks.

## Before you fail over

1. Confirm replication lag is near zero, otherwise you will lose the lag
   window on failover:

```sql
SELECT client_addr, state,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS lag_bytes
FROM pg_stat_replication;
```

2. Announce in `#db-operations` and silence the `PostgresPrimaryDown`
   alert for 15 minutes — the failover *will* fire it.
3. Verify application connection strings use the **cluster endpoint**, not
   the instance endpoint. Apps pinned to the instance endpoint will not
   follow the failover and must be restarted afterwards.

## Execute

```bash
aws rds reboot-db-instance \
  --db-instance-identifier prod-app-db \
  --force-failover
```

Expected downtime is 60–120 seconds while DNS flips to the standby.
Connection pools (PgBouncer) reconnect automatically; long-lived direct
connections receive `57P01 admin shutdown` and must retry.

## Verify

1. `aws rds describe-db-instances --db-instance-identifier prod-app-db`
   shows the new AZ and `available` status.
2. Application error rate returns to baseline within 3 minutes
   (Grafana: `app-slo-overview`).
3. Writes succeed: the synthetic canary `db-write-probe` reports green.
4. Replication resumes to the new standby: lag returns to < 30s within
   15 minutes. If it does not, the standby rebuild may be stuck — open a
   support case before the next maintenance window, not after.

## Rollback

There is no rollback; failing back is simply another failover. Do not fail
back immediately — let the new primary stabilize for at least one hour and
fail back only during a low-traffic window if AZ placement matters.
