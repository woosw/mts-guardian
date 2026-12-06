# 안전한 기본값을 갖춘 S3 버킷: 공개 차단, 암호화, (선택) 버전 관리·수명 주기·정책
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.0" }
  }
}

variable "name" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.name))
    error_message = "S3 버킷 이름 규칙(소문자·숫자·.-, 3~63자)을 지켜야 합니다."
  }
}

variable "force_destroy" {
  type    = bool
  default = false
}

variable "versioning" {
  type    = bool
  default = false
}

variable "expire_prefixes" {
  description = "접두사 → 보관 일수 (예: { \"tmp/\" = 7 })"
  type        = map(number)
  default     = {}
}

variable "noncurrent_expiration_days" {
  description = "버전 관리 시 옛 버전 보관 일수 (0 이면 규칙 없음)"
  type        = number
  default     = 0
}

variable "policy_json" {
  type    = string
  default = null
}

variable "deny_insecure_transport" {
  description = "HTTPS 가 아닌 요청을 버킷 정책으로 거부"
  type        = bool
  default     = true
}

variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_s3_bucket" "this" {
  bucket        = var.name
  force_destroy = var.force_destroy
  tags          = var.tags
}

resource "aws_s3_bucket_public_access_block" "this" {
  bucket                  = aws_s3_bucket.this.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_versioning" "this" {
  count  = var.versioning ? 1 : 0
  bucket = aws_s3_bucket.this.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  count  = length(var.expire_prefixes) > 0 || var.noncurrent_expiration_days > 0 ? 1 : 0
  bucket = aws_s3_bucket.this.id

  dynamic "rule" {
    for_each = var.expire_prefixes
    content {
      id     = "expire-${trimsuffix(rule.key, "/")}"
      status = "Enabled"
      filter { prefix = rule.key }
      expiration { days = rule.value }
    }
  }

  dynamic "rule" {
    for_each = var.noncurrent_expiration_days > 0 ? [1] : []
    content {
      id     = "expire-noncurrent"
      status = "Enabled"
      filter {}
      noncurrent_version_expiration { noncurrent_days = var.noncurrent_expiration_days }
    }
  }
}

# 기본 정책: HTTPS 가 아닌 요청 거부. 호출자 정책(policy_json)이 있으면 합친다.
data "aws_iam_policy_document" "this" {
  source_policy_documents = var.policy_json == null ? [] : [var.policy_json]

  dynamic "statement" {
    for_each = var.deny_insecure_transport ? [1] : []
    content {
      sid       = "DenyInsecureTransport"
      effect    = "Deny"
      actions   = ["s3:*"]
      resources = [aws_s3_bucket.this.arn, "${aws_s3_bucket.this.arn}/*"]
      principals {
        type        = "*"
        identifiers = ["*"]
      }
      condition {
        test     = "Bool"
        variable = "aws:SecureTransport"
        values   = ["false"]
      }
    }
  }
}

resource "aws_s3_bucket_policy" "this" {
  count      = var.policy_json == null && !var.deny_insecure_transport ? 0 : 1
  bucket     = aws_s3_bucket.this.id
  policy     = data.aws_iam_policy_document.this.json
  depends_on = [aws_s3_bucket_public_access_block.this]
}

output "id" { value = aws_s3_bucket.this.id }
output "arn" { value = aws_s3_bucket.this.arn }
output "bucket" { value = aws_s3_bucket.this.bucket }
