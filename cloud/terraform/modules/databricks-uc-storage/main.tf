# Unity Catalog 저장소 (AWS 쪽): 관리 저장소 버킷 + Databricks 가 맡는 IAM 역할.
# 추가로 다른 버킷의 접두사를 읽기 전용으로 열 수 있다 (external location 용).
# Databricks 쪽(storage credential·external location·catalog)은 워크스페이스 프로바이더로 따로 만든다.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws        = { source = "hashicorp/aws", version = ">= 6.0" }
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
  }
}

variable "name" {
  description = "버킷·역할 이름 접두사"
  type        = string
}

variable "aws_account_id" { type = string }

variable "databricks_account_id" {
  description = "storage credential external ID"
  type        = string
}

variable "read_only_prefixes" {
  description = "읽기 전용으로 열 다른 버킷 접두사 목록"
  type = list(object({
    bucket_arn = string
    prefix     = string # 예: "validated/"
  }))
  default = []
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "tags" {
  type    = map(string)
  default = {}
}

locals {
  role_name = "${var.name}-uc-access"
}

module "bucket" {
  source        = "../s3-bucket"
  name          = "${var.name}-uc-${var.aws_account_id}"
  force_destroy = var.force_destroy
  tags          = var.tags
}

# 신뢰 정책: Databricks UC 마스터 역할 + external ID + 자기 가정
data "databricks_aws_unity_catalog_assume_role_policy" "this" {
  aws_account_id = var.aws_account_id
  role_name      = local.role_name
  external_id    = var.databricks_account_id
}

resource "aws_iam_role" "this" {
  name               = local.role_name
  assume_role_policy = data.databricks_aws_unity_catalog_assume_role_policy.this.json
  tags               = var.tags
}

data "aws_iam_policy_document" "this" {
  statement {
    sid       = "BucketRW"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${module.bucket.arn}/*"]
  }
  statement {
    sid       = "BucketList"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [module.bucket.arn]
  }
  dynamic "statement" {
    for_each = var.read_only_prefixes
    content {
      actions   = ["s3:GetObject"]
      resources = ["${statement.value.bucket_arn}/${statement.value.prefix}*"]
    }
  }
  dynamic "statement" {
    for_each = var.read_only_prefixes
    content {
      actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
      resources = [statement.value.bucket_arn]
      condition {
        test     = "StringLike"
        variable = "s3:prefix"
        values   = ["${statement.value.prefix}*", ""]
      }
    }
  }
  statement {
    sid       = "SelfAssume"
    actions   = ["sts:AssumeRole"]
    resources = ["arn:aws:iam::${var.aws_account_id}:role/${local.role_name}"]
  }
}

resource "aws_iam_role_policy" "this" {
  name   = "uc-storage"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.this.json
}

output "role_arn" { value = aws_iam_role.this.arn }
output "bucket" { value = module.bucket.bucket }
output "bucket_arn" { value = module.bucket.arn }
