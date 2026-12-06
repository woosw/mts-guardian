# 계정 보안 기본기 (A: 무료) + 감사·탐지 (B: 소액)
# 샌드박스 SCP 가 계정 단위 설정을 막으면 해당 토글만 false 로.

# ---- A. 무료 ----
resource "aws_ebs_encryption_by_default" "this" {
  enabled = true
}

resource "aws_s3_account_public_access_block" "this" {
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_accessanalyzer_analyzer" "account" {
  count         = var.enable_access_analyzer ? 1 : 0
  analyzer_name = "${local.prefix}-account"
  type          = "ACCOUNT"
}

# ---- B. 감사 로그 버킷: CloudTrail + VPC Flow Logs (AWSLogs/<계정>/{CloudTrail,vpcflowlogs}/) ----
locals {
  trail_name   = "${local.prefix}-trail"
  audit_bucket = "${local.prefix}-audit-${local.account_id}"
  trail_arn    = "arn:aws:cloudtrail:${var.region}:${local.account_id}:trail/${local.trail_name}"
}

data "aws_iam_policy_document" "audit_bucket" {
  # CloudTrail·로그 전송(delivery.logs) 서비스가 버킷 ACL 확인 후 자기 접두사에만 쓴다
  dynamic "statement" {
    for_each = {
      cloudtrail = { principal = "cloudtrail.amazonaws.com", key = "SourceArn", value = local.trail_arn, prefix = "CloudTrail" }
      flowlogs   = { principal = "delivery.logs.amazonaws.com", key = "SourceAccount", value = local.account_id, prefix = "vpcflowlogs" }
    }
    content {
      sid       = "${statement.key}AclCheck"
      actions   = ["s3:GetBucketAcl"]
      resources = ["arn:aws:s3:::${local.audit_bucket}"]
      principals {
        type        = "Service"
        identifiers = [statement.value.principal]
      }
      condition {
        test     = "StringEquals"
        variable = "aws:${statement.value.key}"
        values   = [statement.value.value]
      }
    }
  }
  dynamic "statement" {
    for_each = {
      cloudtrail = { principal = "cloudtrail.amazonaws.com", key = "SourceArn", value = local.trail_arn, prefix = "CloudTrail" }
      flowlogs   = { principal = "delivery.logs.amazonaws.com", key = "SourceAccount", value = local.account_id, prefix = "vpcflowlogs" }
    }
    content {
      sid       = "${statement.key}Write"
      actions   = ["s3:PutObject"]
      resources = ["arn:aws:s3:::${local.audit_bucket}/AWSLogs/${local.account_id}/*"]
      principals {
        type        = "Service"
        identifiers = [statement.value.principal]
      }
      condition {
        test     = "StringEquals"
        variable = "s3:x-amz-acl"
        values   = ["bucket-owner-full-control"]
      }
      condition {
        test     = "StringEquals"
        variable = "aws:${statement.value.key}"
        values   = [statement.value.value]
      }
    }
  }
}

module "audit_bucket" {
  source          = "../../../modules/s3-bucket"
  name            = local.audit_bucket
  force_destroy   = true
  expire_prefixes = { "AWSLogs/" = var.audit_log_retention_days }
  policy_json     = data.aws_iam_policy_document.audit_bucket.json
}

# 관리 이벤트 추적 1개는 무료 (S3 저장 비용만)
resource "aws_cloudtrail" "this" {
  count                         = var.enable_cloudtrail ? 1 : 0
  name                          = local.trail_name
  s3_bucket_name                = module.audit_bucket.bucket
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true # 로그 위변조 검증 (다이제스트 파일)
  depends_on                    = [module.audit_bucket]
}

# ---- B. GuardDuty: 첫 30일 무료. 시연 뒤 enable_guardduty=false ----
resource "aws_guardduty_detector" "this" {
  count                        = var.enable_guardduty ? 1 : 0
  enable                       = true
  finding_publishing_frequency = "SIX_HOURS"
}

# 심각도 7 이상 탐지 → 운영 알림 메일
resource "aws_cloudwatch_event_rule" "guardduty_high" {
  count = var.enable_guardduty ? 1 : 0
  name  = "${local.prefix}-guardduty-high"
  event_pattern = jsonencode({
    source        = ["aws.guardduty"]
    "detail-type" = ["GuardDuty Finding"]
    detail        = { severity = [{ numeric = [">=", 7] }] }
  })
}

resource "aws_cloudwatch_event_target" "guardduty_high" {
  count = var.enable_guardduty ? 1 : 0
  rule  = aws_cloudwatch_event_rule.guardduty_high[0].name
  arn   = aws_sns_topic.alerts.arn
}

data "aws_iam_policy_document" "alerts_topic" {
  statement {
    sid       = "EventBridgePublish"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
  statement {
    sid       = "CloudWatchAlarms"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts_topic.json
}
