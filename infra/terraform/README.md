# Infrastructure

Terraform for a complete AWS deployment target: VPC, EKS, and RDS
PostgreSQL 16 (pgvector is available as a standard extension; the
application creates it on first connection).

```
infra/terraform/
└── envs/
    └── dev/        # one directory per environment, one state per directory
```

## Prerequisites

- Terraform >= 1.7
- AWS credentials with rights to create VPC/EKS/RDS (use a role, not root)
- An S3 bucket + DynamoDB table for remote state (first time only)

## Usage

```bash
cd infra/terraform/envs/dev

# 1. Configure remote state: uncomment the backend block in versions.tf
#    and point it at your state bucket.

terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

Connect kubectl and fetch the DB credentials:

```bash
aws eks update-kubeconfig --name "$(terraform output -raw cluster_name)"
aws secretsmanager get-secret-value \
  --secret-id "$(terraform output -raw db_master_secret_arn)" \
  --query SecretString --output text
```

Then follow [docs/deployment.md](../../docs/deployment.md) to create the
application secret and install the Helm chart.

## Cost warning

This environment costs roughly **$6–8/day** (EKS control plane ~$2.40, NAT
gateway ~$1.10, 2×t3.large ~$4, RDS t4g.small ~$0.80). Destroy it when not
in use:

```bash
terraform destroy
```

## Design notes

- **Registry modules over hand-rolled**: `terraform-aws-modules/{vpc,eks,rds}`
  encode correct defaults (IMDSv2, IRSA, subnet tagging); versions are pinned
  and upgraded deliberately.
- **No plaintext secrets in state**: the RDS master password is generated and
  rotated by RDS itself (`manage_master_user_password`), surfaced only through
  Secrets Manager.
- **Dev trade-offs are labeled**: single NAT gateway, no Multi-AZ, public EKS
  endpoint, no deletion protection. Each is commented inline with what
  production changes.
