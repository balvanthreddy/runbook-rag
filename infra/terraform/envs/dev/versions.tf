terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.50"
    }
  }

  # Remote state: uncomment and adjust after creating the bucket/table once.
  # State contains resource metadata — keep the bucket private and encrypted.
  #
  # backend "s3" {
  #   bucket         = "yourorg-terraform-state"
  #   key            = "runbook-rag/dev/terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "terraform-locks"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "runbook-rag"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
