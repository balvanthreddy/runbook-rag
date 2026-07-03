# Deployment Guide

Three targets, in increasing order of effort: local compose, an existing
Kubernetes cluster via Helm, and a from-scratch AWS environment via
Terraform.

## 1. Local (docker compose)

```bash
docker compose up -d --build                 # pgvector + API (offline fake providers)
docker compose --profile obs up -d           # + Prometheus + Grafana
```

Ingest the sample corpus from the host:

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
RAG_EMBEDDING_PROVIDER=fake RAG_EMBEDDING_DIM=256 \
  .venv/bin/runbook-rag-ingest sample_docs
```

Point at real providers by creating `.env` (see `.env.example`) and
re-running `docker compose up -d`.

## 2. Kubernetes (Helm)

### Prerequisites

- A PostgreSQL 15+ instance with the pgvector extension available
  (RDS PostgreSQL 16 works out of the box; the app runs
  `CREATE EXTENSION IF NOT EXISTS vector` on startup, which requires the
  extension to be allowed — true by default on RDS).
- A container registry holding the image (`make docker-build`, push, or use
  the GHCR image published by the release workflow).

### Create the application secret

The chart never templates secrets. Create one out of band — with External
Secrets Operator, Sealed Secrets, or directly:

```bash
kubectl create namespace runbook-rag
kubectl create secret generic runbook-rag-secrets -n runbook-rag \
  --from-literal=RAG_DATABASE_URL='postgresql://runbook:<password>@<host>:5432/runbook_rag' \
  --from-literal=RAG_EMBEDDING_API_KEY='<key>' \
  --from-literal=RAG_LLM_API_KEY='<key>' \
  --from-literal=RAG_API_KEYS='<generate one per consumer: openssl rand -hex 24>'
```

> **Bedrock instead of API keys:** set `config.llmProvider=bedrock`, leave
> `RAG_LLM_API_KEY` out, and annotate the service account with an IRSA role
> that allows `bedrock:InvokeModel`:
> `serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=<role-arn>`.

### Install

```bash
helm install runbook-rag deploy/helm/runbook-rag -n runbook-rag \
  --set image.repository=ghcr.io/<you>/runbook-rag \
  --set image.tag=0.1.0 \
  --set config.embeddingModel=text-embedding-3-small \
  --set config.embeddingDim="1536"
```

Verify:

```bash
kubectl rollout status deploy/runbook-rag -n runbook-rag
kubectl run curl --rm -it --image=curlimages/curl --restart=Never -- \
  curl -s http://runbook-rag.runbook-rag.svc/readyz
```

### Ingest your runbooks

One-off, from anywhere with DB access:

```bash
RAG_DATABASE_URL=... runbook-rag-ingest path/to/runbooks --strict
```

Or enable scheduled ingestion from a git repository (recommended — git
review becomes your corpus governance):

```bash
helm upgrade runbook-rag deploy/helm/runbook-rag -n runbook-rag --reuse-values \
  --set ingestion.enabled=true \
  --set ingestion.gitRepo=https://github.com/<org>/runbooks.git \
  --set ingestion.schedule="0 * * * *"
```

Checksum comparison makes unchanged re-runs free (no embedding calls).

### Monitoring

With the Prometheus Operator installed:

```bash
helm upgrade ... --set metrics.serviceMonitor.enabled=true
```

Import `dashboards/runbook-rag.json` into Grafana.

## 3. AWS from scratch (Terraform)

[infra/terraform/envs/dev](../infra/terraform/envs/dev) provisions VPC, EKS,
and RDS PostgreSQL 16. See [infra/terraform/README.md](../infra/terraform/README.md)
for usage, state management, and the ~$6–8/day cost warning.

After `terraform apply`:

```bash
aws eks update-kubeconfig --name "$(terraform output -raw cluster_name)"
# DB credentials live in Secrets Manager:
aws secretsmanager get-secret-value \
  --secret-id "$(terraform output -raw db_master_secret_arn)" \
  --query SecretString --output text
```

Then follow the Helm steps above using the RDS endpoint from
`terraform output db_endpoint`.

## Production checklist

- [ ] `RAG_API_KEYS` set (or an authenticating proxy/ingress in front)
- [ ] TLS terminated at ingress; `ingress.tls` configured
- [ ] Embedding dimension matches the model **before first ingest**
      (changing it later requires re-ingesting the corpus)
- [ ] Postgres backups enabled and restore tested
- [ ] ServiceMonitor on; alerts on `rag_retrieval_degraded_total` and the
      grounded-ratio panel thresholds
- [ ] `RAG_LOG_FORMAT=json` (chart default) so logs are parseable
- [ ] Bedrock via IRSA rather than static keys where applicable
- [ ] Ingestion git repo protected by branch review — it is the corpus
      trust boundary (see ADR-0004)
