# 20-network: 워크로드 VPC(스포크) + 선택 허브(TGW + Egress VPC).
#   출구 = enable_hub ? 허브 NAT : (enable_nat ? 자체 NAT : 없음)
#   EKS·Databricks 를 켜기 전에 enable_nat 또는 enable_hub 를 true 로 apply 한다.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  backend "s3" {
    key          = "dev/20-network.tfstate"
    region       = "ap-southeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = local.tags }
}

locals {
  prefix = "${var.project}-${var.env}"
  tags   = { Project = var.project, Env = var.env, ManagedBy = "terraform", Owner = var.owner, Component = "20-network" }
  azs    = [for s in var.az_suffixes : "${var.region}${s}"]
}

data "terraform_remote_state" "foundation" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/10-foundation.tfstate", region = var.region }
}

module "hub" {
  source      = "../../../modules/network/hub"
  count       = var.enable_hub ? 1 : 0
  name        = local.prefix
  cidr        = var.hub_cidr
  azs         = local.azs
  spoke_cidrs = [var.vpc_cidr]
}

module "spoke" {
  source   = "../../../modules/network/vpc"
  name     = local.prefix
  cidr     = var.vpc_cidr
  azs      = local.azs
  subnets  = var.subnets
  nat_mode = var.enable_nat && !var.enable_hub ? "single" : "none"
  transit_gateway = var.enable_hub ? {
    id            = module.hub[0].tgw_id
    subnet        = "tgw"
    default_route = true
  } : null
  flow_log_bucket_arn = var.enable_flow_logs ? data.terraform_remote_state.foundation.outputs.audit_bucket.arn : null
}
