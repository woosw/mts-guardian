# 40-ops: 운영 자동화 Lambda 3종 (VPC 밖, 무료 한도)
#   cost-guard     : EventBridge 매일 밤 + 예산 SNS → EKS 노드 0대, Databricks 클러스터 종료
#   promotion-hook : 학습 Job 성공 웹훅 → Function URL → champion 버전을 서빙에 반영
#   claims-ingest  : S3 inbox/*.jsonl → SQS(+DLQ) → 검증 → validated/ · quarantine/
# 읽는 상태: 10-foundation, 30-platform(워크스페이스 URL, 없으면 빈 값)
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
  }
  backend "s3" {
    key          = "dev/40-ops.tfstate"
    region       = "ap-southeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = local.tags }
}

data "terraform_remote_state" "foundation" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/10-foundation.tfstate", region = var.region }
}

data "terraform_remote_state" "platform" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/30-platform.tfstate", region = var.region }
}

locals {
  prefix     = "${var.project}-${var.env}"
  tags       = { Project = var.project, Env = var.env, ManagedBy = "terraform", Owner = var.owner, Component = "40-ops" }
  foundation = data.terraform_remote_state.foundation.outputs
  platform   = data.terraform_remote_state.platform.outputs
  code       = "${path.module}/../../../../lambda"
  build      = "${path.module}/.build"
  ssm        = local.foundation.ssm_parameters
  dbx_host   = coalesce(try(local.platform.databricks_workspace_url, null), var.databricks_host, "-") # workspace_url 은 https:// 포함
  eks_name   = "${local.prefix}-eks"
}

# ---- cost-guard ----
data "aws_iam_policy_document" "cost_guard" {
  statement {
    actions   = ["eks:DescribeNodegroup", "eks:UpdateNodegroupConfig"]
    resources = ["arn:aws:eks:${var.region}:${local.foundation.account_id}:nodegroup/${local.eks_name}/*/*"]
  }
  statement {
    actions   = ["ssm:GetParameter"]
    resources = [local.ssm["databricks-token"].arn]
  }
}

module "cost_guard" {
  source      = "../../../modules/lambda-function"
  count       = var.enable_cost_guard ? 1 : 0
  name        = "${local.prefix}-cost-guard"
  source_dir  = "${local.code}/cost_guard"
  build_dir   = local.build
  policy_json = data.aws_iam_policy_document.cost_guard.json
  environment = {
    EKS_CLUSTER     = local.eks_name
    EKS_NODEGROUP   = "default"
    DATABRICKS_HOST = local.dbx_host == "-" ? "" : local.dbx_host
    TOKEN_PARAM     = local.ssm["databricks-token"].name
  }
}

resource "aws_cloudwatch_event_rule" "cost_guard" {
  count               = var.enable_cost_guard ? 1 : 0
  name                = "${local.prefix}-cost-guard"
  schedule_expression = var.cost_guard_cron
}

resource "aws_cloudwatch_event_target" "cost_guard" {
  count = var.enable_cost_guard ? 1 : 0
  rule  = aws_cloudwatch_event_rule.cost_guard[0].name
  arn   = module.cost_guard[0].arn
}

resource "aws_lambda_permission" "cost_guard_events" {
  count         = var.enable_cost_guard ? 1 : 0
  statement_id  = "events"
  action        = "lambda:InvokeFunction"
  function_name = module.cost_guard[0].name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.cost_guard[0].arn
}

resource "aws_sns_topic_subscription" "cost_guard" {
  count     = var.enable_cost_guard ? 1 : 0
  topic_arn = local.foundation.budget_topic_arn
  protocol  = "lambda"
  endpoint  = module.cost_guard[0].arn
}

resource "aws_lambda_permission" "cost_guard_sns" {
  count         = var.enable_cost_guard ? 1 : 0
  statement_id  = "sns"
  action        = "lambda:InvokeFunction"
  function_name = module.cost_guard[0].name
  principal     = "sns.amazonaws.com"
  source_arn    = local.foundation.budget_topic_arn
}

# ---- promotion-hook ----
data "aws_iam_policy_document" "promotion" {
  statement {
    actions   = ["ssm:GetParameter"]
    resources = [local.ssm["databricks-token"].arn, local.ssm["promotion-hook-secret"].arn]
  }
}

module "promotion_hook" {
  source       = "../../../modules/lambda-function"
  count        = var.enable_promotion_hook ? 1 : 0
  name         = "${local.prefix}-promotion-hook"
  source_dir   = "${local.code}/promotion_hook"
  build_dir    = local.build
  policy_json  = data.aws_iam_policy_document.promotion.json
  function_url = "NONE" # 인증은 함수 안 Basic + SSM 비밀
  environment = {
    DATABRICKS_HOST   = local.dbx_host == "-" ? "" : local.dbx_host
    TOKEN_PARAM       = local.ssm["databricks-token"].name
    HOOK_SECRET_PARAM = local.ssm["promotion-hook-secret"].name
    UC_MODEL          = var.uc_model_name
    SERVING_ENDPOINT  = var.serving_endpoint_name
    CANARY_PERCENT    = tostring(var.canary_percent)
  }
}

# ---- claims-ingest ----
resource "aws_sqs_queue" "ingest_dlq" {
  count                     = var.enable_claims_ingest ? 1 : 0
  name                      = "${local.prefix}-claims-ingest-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "ingest" {
  count                      = var.enable_claims_ingest ? 1 : 0
  name                       = "${local.prefix}-claims-ingest"
  visibility_timeout_seconds = 720 # 함수 timeout(120) × 6
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.ingest_dlq[0].arn
    maxReceiveCount     = 5
  })
}

data "aws_iam_policy_document" "ingest_queue" {
  count = var.enable_claims_ingest ? 1 : 0
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.ingest[0].arn]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [local.foundation.data_bucket.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "ingest" {
  count     = var.enable_claims_ingest ? 1 : 0
  queue_url = aws_sqs_queue.ingest[0].id
  policy    = data.aws_iam_policy_document.ingest_queue[0].json
}

resource "aws_s3_bucket_notification" "inbox" {
  count  = var.enable_claims_ingest ? 1 : 0
  bucket = local.foundation.data_bucket.name
  queue {
    queue_arn     = aws_sqs_queue.ingest[0].arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "inbox/"
    filter_suffix = ".jsonl"
  }
  depends_on = [aws_sqs_queue_policy.ingest]
}

data "aws_iam_policy_document" "ingest" {
  count = var.enable_claims_ingest ? 1 : 0
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${local.foundation.data_bucket.arn}/inbox/*"]
  }
  statement {
    actions   = ["s3:PutObject"]
    resources = ["${local.foundation.data_bucket.arn}/validated/*", "${local.foundation.data_bucket.arn}/quarantine/*"]
  }
  statement {
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.ingest[0].arn]
  }
}

module "claims_ingest" {
  source      = "../../../modules/lambda-function"
  count       = var.enable_claims_ingest ? 1 : 0
  name        = "${local.prefix}-claims-ingest"
  source_dir  = "${local.code}/claims_ingest"
  build_dir   = local.build
  timeout     = 120
  policy_json = data.aws_iam_policy_document.ingest[0].json
}

resource "aws_lambda_event_source_mapping" "ingest" {
  count                   = var.enable_claims_ingest ? 1 : 0
  event_source_arn        = aws_sqs_queue.ingest[0].arn
  function_name           = module.claims_ingest[0].arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]
}

resource "aws_cloudwatch_metric_alarm" "ingest_dlq" {
  count               = var.enable_claims_ingest ? 1 : 0
  alarm_name          = "${local.prefix}-claims-ingest-dlq"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.ingest_dlq[0].name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = [local.foundation.alerts_topic_arn]
}
