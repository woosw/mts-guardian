# Unity Catalog 저장소: 카탈로그 관리 저장소(테이블·볼륨·모델 파일·추론 테이블) + 데이터 버킷 validated/ 읽기.
# Databricks 는 이 IAM 역할을 storage credential 로 맡아 S3 에 접근한다 (S3 게이트웨이 엔드포인트 경유, NAT 비용 없음).
# Databricks 쪽 storage credential·external location·catalog 는 ../workspace 스택.
locals {
  uc_role_name = "${local.prefix}-uc-access"
}

resource "aws_s3_bucket" "uc" {
  count         = local.dbx
  bucket        = "${local.prefix}-uc-${local.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "uc" {
  count                   = local.dbx
  bucket                  = aws_s3_bucket.uc[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uc" {
  count  = local.dbx
  bucket = aws_s3_bucket.uc[0].id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

# 신뢰 정책: Databricks UC 마스터 역할 + external ID(계정 ID) + 자기 자신(자기 가정 필수 조건)
data "databricks_aws_unity_catalog_assume_role_policy" "uc" {
  count          = local.dbx
  provider       = databricks.mws
  aws_account_id = local.account_id
  role_name      = local.uc_role_name
  external_id    = var.databricks_account_id
}

resource "aws_iam_role" "uc" {
  count              = local.dbx
  name               = local.uc_role_name
  assume_role_policy = data.databricks_aws_unity_catalog_assume_role_policy.uc[0].json
}

# 권한: UC 버킷 읽기·쓰기, 데이터 버킷은 validated/ 읽기만
data "aws_iam_policy_document" "uc" {
  count = local.dbx
  statement {
    sid       = "UcBucketRW"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.uc[0].arn}/*"]
  }
  statement {
    sid       = "UcBucketList"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.uc[0].arn]
  }
  statement {
    sid       = "ValidatedRead"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.data.arn}/validated/*"]
  }
  statement {
    sid       = "ValidatedList"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [aws_s3_bucket.data.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["validated/*", "validated/", ""]
    }
  }
  statement {
    sid       = "SelfAssume"
    actions   = ["sts:AssumeRole"]
    resources = ["arn:aws:iam::${local.account_id}:role/${local.uc_role_name}"]
  }
}

resource "aws_iam_role_policy" "uc" {
  count  = local.dbx
  name   = "uc-storage"
  role   = aws_iam_role.uc[0].id
  policy = data.aws_iam_policy_document.uc[0].json
}
