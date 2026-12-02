data "aws_caller_identity" "me" {}

locals {
  name   = "mts-guardian"
  prefix = "${local.name}-${var.env}"
}

# 원본 데이터·산출물 버킷 (공개 차단, 암호화, 90일 뒤 정리)
resource "aws_s3_bucket" "data" {
  bucket = "${local.prefix}-data-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    id     = "expire-tmp"
    status = "Enabled"
    filter { prefix = "tmp/" }
    expiration { days = 7 }
  }
  rule {
    id     = "expire-artifacts"
    status = "Enabled"
    filter { prefix = "artifacts/" }
    expiration { days = 90 }
  }
}

# 컨테이너 이미지 (무료 500MB → 최근 3개만 보관)
resource "aws_ecr_repository" "api" {
  name                 = "${local.name}/api"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecr_lifecycle_policy" "api" {
  repository = aws_ecr_repository.api.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 3"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
      action       = { type = "expire" }
    }]
  })
}

# Kafka 토픽 → SQS 큐 (+ DLQ, 재시도 5번)
locals {
  queues = ["order-attempts", "incident-events", "app-telemetry", "claims"]
}

resource "aws_sqs_queue" "dlq" {
  for_each                  = toset(local.queues)
  name                      = "${local.prefix}-${each.key}-dlq"
  message_retention_seconds = 1209600 # 14일
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "q" {
  for_each                   = toset(local.queues)
  name                       = "${local.prefix}-${each.key}"
  visibility_timeout_seconds = 60
  message_retention_seconds  = 345600 # 4일
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

# 비밀값: SSM Parameter Store (Standard, 무료). 값은 콘솔/CLI 로 사용자가 넣고 Terraform 은 자리만 만든다.
resource "aws_ssm_parameter" "secrets" {
  for_each = toset(["databricks-token", "llm-api-key", "db-password"])
  name     = "/${local.name}/${var.env}/${each.key}"
  type     = "SecureString"
  value    = "CHANGE_ME"
  lifecycle { ignore_changes = [value] }
}
