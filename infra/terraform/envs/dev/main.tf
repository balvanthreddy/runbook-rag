# Dev environment: VPC + EKS + RDS PostgreSQL (pgvector).
#
# Community modules (terraform-aws-modules/*) are used deliberately: they
# encode years of hard-won defaults (NAT topology, IMDSv2, IRSA, subnet
# tagging for load balancers) that a hand-rolled module would re-learn the
# painful way. Versions are pinned; upgrades are explicit PRs.

locals {
  name = "runbook-rag-${var.environment}"
  azs  = slice(data.aws_availability_zones.available.names, 0, 2)
}

data "aws_availability_zones" "available" {
  state = "available"
}

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.8"

  name = local.name
  cidr = var.vpc_cidr
  azs  = local.azs

  private_subnets  = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 4, i)]
  public_subnets   = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 4, i + 4)]
  database_subnets = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 4, i + 8)]

  # One NAT gateway: this is dev — availability of egress is not worth 2x
  # the NAT cost. Production would set one_nat_gateway_per_az = true.
  enable_nat_gateway = true
  single_nat_gateway = true

  create_database_subnet_group = true

  # Subnet tags required by the AWS Load Balancer Controller.
  public_subnet_tags = {
    "kubernetes.io/role/elb" = "1"
  }
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = "1"
  }
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.13"

  cluster_name    = local.name
  cluster_version = var.kubernetes_version

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  # Dev convenience; production restricts to the corporate CIDR or goes
  # private-only with a bastion/VPN path.
  cluster_endpoint_public_access = true

  enable_cluster_creator_admin_permissions = true
  enable_irsa                              = true

  eks_managed_node_groups = {
    default = {
      instance_types = var.node_instance_types
      min_size       = 1
      max_size       = 4
      desired_size   = var.node_desired_size

      metadata_options = {
        http_tokens                 = "required" # IMDSv2 only
        http_put_response_hop_limit = 1
      }
    }
  }
}

resource "aws_security_group" "db" {
  name_prefix = "${local.name}-db-"
  description = "Postgres access from EKS worker nodes only"
  vpc_id      = module.vpc.vpc_id

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "db_from_nodes" {
  security_group_id            = aws_security_group.db.id
  description                  = "Postgres from EKS nodes"
  from_port                    = 5432
  to_port                      = 5432
  ip_protocol                  = "tcp"
  referenced_security_group_id = module.eks.node_security_group_id
}

module "rds" {
  source  = "terraform-aws-modules/rds/aws"
  version = "~> 6.7"

  identifier = local.name

  engine               = "postgres"
  engine_version       = "16.3"
  family               = "postgres16"
  major_engine_version = "16"
  instance_class       = var.db_instance_class

  allocated_storage = var.db_allocated_storage
  storage_encrypted = true

  db_name  = "runbook_rag"
  username = "runbook"
  port     = 5432

  # Master password is generated and stored by RDS in Secrets Manager;
  # it never touches Terraform state in plaintext.
  manage_master_user_password = true

  multi_az               = false # dev; enable for production
  db_subnet_group_name   = module.vpc.database_subnet_group_name
  vpc_security_group_ids = [aws_security_group.db.id]

  backup_retention_period = 7
  deletion_protection     = false # dev; must be true in production
  skip_final_snapshot     = true  # dev only

  performance_insights_enabled = true
}
