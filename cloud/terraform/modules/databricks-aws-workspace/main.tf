# Databricks on AWS 워크스페이스 (고객 관리형 VPC): 교차 계정 역할, 루트 버킷, 네트워크, 워크스페이스.
# databricks 프로바이더는 계정 수준(accounts.cloud.databricks.com)으로 넘겨야 한다:
#   providers = { databricks = databricks.mws }
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws        = { source = "hashicorp/aws", version = ">= 6.0" }
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
  }
}

variable "name" { type = string }

variable "databricks_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9a-f-]{36}$", var.databricks_account_id))
    error_message = "Databricks 계정 ID(UUID)를 넣어야 합니다."
  }
}

variable "region" { type = string }
variable "aws_account_id" { type = string }
variable "vpc_id" { type = string }

variable "subnet_ids" {
  description = "클러스터 서브넷 (서로 다른 영역 2개 이상, 넷마스크 /17~/26)"
  type        = list(string)
  validation {
    condition     = length(var.subnet_ids) >= 2
    error_message = "서브넷이 2개 이상 필요합니다."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}

# 1) 교차 계정 역할
data "databricks_aws_assume_role_policy" "this" {
  external_id = var.databricks_account_id
}

data "databricks_aws_crossaccount_policy" "this" {
  policy_type = "customer" # 고객 관리형 VPC (VPC 생성 권한 없음)
}

resource "aws_iam_role" "cross" {
  name               = "${var.name}-dbx-crossaccount"
  assume_role_policy = data.databricks_aws_assume_role_policy.this.json
  tags               = var.tags
}

resource "aws_iam_role_policy" "cross" {
  name   = "databricks"
  role   = aws_iam_role.cross.id
  policy = data.databricks_aws_crossaccount_policy.this.json
}

resource "databricks_mws_credentials" "this" {
  credentials_name = "${var.name}-creds"
  role_arn         = aws_iam_role.cross.arn
}

# 2) 루트 버킷
module "root_bucket" {
  source        = "../s3-bucket"
  name          = "${var.name}-dbx-root-${var.aws_account_id}"
  force_destroy = true
  policy_json   = data.databricks_aws_bucket_policy.this.json
  tags          = var.tags
}

data "databricks_aws_bucket_policy" "this" {
  bucket = "${var.name}-dbx-root-${var.aws_account_id}"
}

resource "databricks_mws_storage_configurations" "this" {
  account_id                 = var.databricks_account_id
  storage_configuration_name = "${var.name}-storage"
  bucket_name                = module.root_bucket.bucket
}

# 3) 네트워크
resource "aws_security_group" "this" {
  name        = "${var.name}-dbx"
  description = "Databricks classic compute"
  vpc_id      = var.vpc_id

  ingress {
    description = "intra-cluster"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    self        = true
  }
  egress {
    description = "control plane, S3, package repos"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = merge(var.tags, { Name = "${var.name}-dbx" })
}

resource "databricks_mws_networks" "this" {
  account_id         = var.databricks_account_id
  network_name       = "${var.name}-network"
  vpc_id             = var.vpc_id
  subnet_ids         = var.subnet_ids
  security_group_ids = [aws_security_group.this.id]
}

# 4) 워크스페이스 (역할 전파 지연으로 첫 apply 가 실패하면 재실행)
resource "databricks_mws_workspaces" "this" {
  account_id               = var.databricks_account_id
  workspace_name           = var.name
  aws_region               = var.region
  credentials_id           = databricks_mws_credentials.this.credentials_id
  storage_configuration_id = databricks_mws_storage_configurations.this.storage_configuration_id
  network_id               = databricks_mws_networks.this.network_id
  depends_on               = [aws_iam_role_policy.cross, module.root_bucket]
}

output "workspace_url" { value = databricks_mws_workspaces.this.workspace_url }
output "workspace_id" { value = databricks_mws_workspaces.this.workspace_id }
output "root_bucket" { value = module.root_bucket.bucket }
