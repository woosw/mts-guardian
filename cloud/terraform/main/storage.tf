data "aws_caller_identity" "me" {}

locals {
  name       = "mts-guardian"
  prefix     = "${local.name}-${var.env}" # 이름 규칙: {프로젝트}-{환경}-{구성요소}
  account_id = data.aws_caller_identity.me.account_id
}

# 데이터 버킷 (공개 차단, 암호화)
#   inbox/      청구 파일 업로드 → 수집 Lambda
#   validated/  검증 통과 (Databricks 가 읽음)
#   quarantine/ 검증 실패
resource "aws_s3_bucket" "data" {
  bucket        = "${local.prefix}-data-${local.account_id}"
  force_destroy = true # 시연용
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
    id     = "expire-quarantine"
    status = "Enabled"
    filter { prefix = "quarantine/" }
    expiration { days = 30 }
  }
  rule {
    id     = "expire-tmp"
    status = "Enabled"
    filter { prefix = "tmp/" }
    expiration { days = 7 }
  }
}

# 컨테이너 이미지: 백엔드·프런트엔드 (최근 5개만)
resource "aws_ecr_repository" "app" {
  for_each             = toset(["backend", "frontend"])
  name                 = "${local.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = true
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecr_lifecycle_policy" "app" {
  for_each   = aws_ecr_repository.app
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 5"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}

# 비밀값: SSM Parameter Store (Standard, 무료). Terraform 은 자리만 만들고 값은 사용자가 CLI 로 넣는다.
resource "aws_ssm_parameter" "secrets" {
  for_each = toset([
    "databricks-token",      # Lambda·백엔드가 Databricks API·서빙 호출
    "promotion-hook-secret", # 승격 웹훅 HMAC 키
    "llm-api-key",
    "db-password",
  ])
  name  = "/${local.name}/${var.env}/${each.key}"
  type  = "SecureString"
  value = "CHANGE_ME"
  lifecycle { ignore_changes = [value] }
}
