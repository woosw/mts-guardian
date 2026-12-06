# 30-platform: EKS(백엔드·프런트엔드·Kafka·모니터링) + Databricks on AWS 워크스페이스 + UC 저장소.
# 읽는 상태: 10-foundation(버킷·SSM), 20-network(VPC·서브넷). 시연 때만 켠다.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws        = { source = "hashicorp/aws", version = "~> 6.0" }
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
  }
  backend "s3" {
    key          = "dev/30-platform.tfstate"
    region       = "ap-southeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = local.tags }
}

# 계정 수준 (워크스페이스 생성). 인증: DATABRICKS_CLIENT_ID / DATABRICKS_CLIENT_SECRET
provider "databricks" {
  alias      = "mws"
  host       = "https://accounts.cloud.databricks.com"
  account_id = var.databricks_account_id
}

data "terraform_remote_state" "foundation" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/10-foundation.tfstate", region = var.region }
}

data "terraform_remote_state" "network" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/20-network.tfstate", region = var.region }
}

locals {
  prefix     = "${var.project}-${var.env}"
  tags       = { Project = var.project, Env = var.env, ManagedBy = "terraform", Owner = var.owner, Component = "30-platform" }
  foundation = data.terraform_remote_state.foundation.outputs
  network    = data.terraform_remote_state.network.outputs
}

check "egress_ready" {
  assert {
    condition     = !(var.enable_eks || var.enable_databricks) || local.network.egress != "none"
    error_message = "EKS·Databricks 는 출구가 필요합니다. 20-network 에서 enable_nat 또는 enable_hub 를 켜고 apply 하세요."
  }
}

# ---- EKS ----
data "aws_iam_policy_document" "backend" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = [local.foundation.ssm_path_arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.foundation.data_bucket.arn}/*"]
  }
}

module "eks" {
  source              = "../../../modules/eks-cluster"
  count               = var.enable_eks ? 1 : 0
  name                = "${local.prefix}-eks"
  kubernetes_version  = var.eks_version
  subnet_ids          = local.network.subnet_ids["eks"]
  public_access_cidrs = var.eks_public_access_cidrs
  node_groups = {
    default = {
      instance_types = var.eks_instance_types
      capacity_type  = var.eks_spot ? "SPOT" : "ON_DEMAND"
      desired_size   = var.eks_node_count
      max_size       = var.eks_node_count + 1
    }
  }
  pod_identities = {
    backend = { namespace = "mts", service_account = "mts-backend", policy_json = data.aws_iam_policy_document.backend.json }
  }
  admin_principal_arns = var.eks_admin_principal_arns
}

# ---- Databricks ----
module "databricks_workspace" {
  source                = "../../../modules/databricks-aws-workspace"
  count                 = var.enable_databricks ? 1 : 0
  providers             = { databricks = databricks.mws }
  name                  = local.prefix
  databricks_account_id = var.databricks_account_id
  region                = var.region
  aws_account_id        = local.foundation.account_id
  vpc_id                = local.network.vpc_id
  subnet_ids            = local.network.subnet_ids["dbx"]
}

module "uc_storage" {
  source                = "../../../modules/databricks-uc-storage"
  count                 = var.enable_databricks ? 1 : 0
  providers             = { databricks = databricks.mws }
  name                  = local.prefix
  aws_account_id        = local.foundation.account_id
  databricks_account_id = var.databricks_account_id
  force_destroy         = true
  read_only_prefixes    = [{ bucket_arn = local.foundation.data_bucket.arn, prefix = "validated/" }]
}
