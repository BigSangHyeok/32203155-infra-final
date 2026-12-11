terraform {
  required_version = "~> 1.11.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.25.0"
    }
  }
}
provider "aws" {
  region              = "ap-northeast-2"
  allowed_account_ids = [var.account_id]
}
