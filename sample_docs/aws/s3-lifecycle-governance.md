---
title: S3 Storage Lifecycle Governance
service: aws-storage
owner: cloud-platform
severity: routine
---

# S3 Storage Lifecycle Governance

Standards for lifecycle policies on shared S3 buckets. Applies to all
buckets tagged `data-tier: managed`. The goal is predictable cost without
surprising data owners: expiration is opt-in per prefix, transitions are
default.

## Default lifecycle policy

Every managed bucket gets this baseline via the Terraform module
(`modules/s3-managed-bucket`):

- Day 0–30: `STANDARD`
- Day 30: transition to `STANDARD_IA` (objects ≥ 128 KiB only — smaller
  objects cost *more* in IA due to the per-object minimum)
- Day 90: transition to `GLACIER_IR`
- Day 365: transition to `DEEP_ARCHIVE` **only** for prefixes explicitly
  tagged `archive-eligible: true`
- Incomplete multipart uploads: aborted after 7 days (this alone is
  frequently a five-figure annual saving on active buckets)
- Noncurrent versions: retained 30 days, then expired, keeping the last 3

## Requesting an exception

Data owners request deviations by PR against the bucket's
`lifecycle_overrides` variable — never by console edits. Console changes
are reverted by the nightly drift-detection pipeline and reported to
`#cloud-governance`.

## Verifying what a bucket actually does

```bash
aws s3api get-bucket-lifecycle-configuration --bucket <bucket>
aws s3api list-object-versions --bucket <bucket> --prefix <prefix> --max-keys 5
```

For cost attribution, the Storage Lens dashboard breaks usage down by
prefix; check it before assuming a lifecycle rule is misfiring — the top
cause of "lifecycle not working" reports is data landing under a prefix
the rule does not cover.

## Restoring archived objects

`GLACIER_IR` objects are readable in milliseconds (no restore needed).
`DEEP_ARCHIVE` requires a restore job:

```bash
aws s3api restore-object --bucket <bucket> --key <key> \
  --restore-request 'Days=7,GlacierJobParameters={Tier=Bulk}'
```

Bulk tier completes within 48 hours and is the default; use `Standard`
(12 hours) only with data-owner approval, and never `Expedited` for bulk
restores — the per-GB retrieval cost is an order of magnitude higher.

## Compliance notes

Buckets holding regulated data additionally carry Object Lock in
compliance mode with the retention period set by the data classification,
and lifecycle *expiration* rules are forbidden on those prefixes. The
Terraform module enforces this combination; do not hand-edit around it.
