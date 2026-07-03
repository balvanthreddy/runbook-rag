output "cluster_name" {
  description = "EKS cluster name (for aws eks update-kubeconfig)"
  value       = module.eks.cluster_name
}

output "cluster_endpoint" {
  description = "EKS API server endpoint"
  value       = module.eks.cluster_endpoint
}

output "db_endpoint" {
  description = "RDS endpoint for RAG_DATABASE_URL"
  value       = module.rds.db_instance_endpoint
}

output "db_master_secret_arn" {
  description = "Secrets Manager ARN holding the RDS master credentials"
  value       = module.rds.db_instance_master_user_secret_arn
}

output "vpc_id" {
  description = "VPC id"
  value       = module.vpc.vpc_id
}
