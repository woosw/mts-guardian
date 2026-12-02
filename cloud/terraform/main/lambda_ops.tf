# 운영 자동화 Lambda 3종 (VPC 밖, Python 3.12 arm64, 무료 한도 안)
#   cost-guard      : 매일 밤·예산 경보 → EKS 노드 0대, Databricks 클러스터 종료
#   promotion-hook  : 학습 Job 성공 웹훅(Function URL) → champion 버전을 서빙에 반영
#   claims-ingest   : S3 inbox/ 업로드 → SQS(+DLQ) → 검증 → validated/ · quarantine/
locals {
  lambdas = {
    cost-guard     = var.enable_cost_guard
    promotion-hook = var.enable_promotion_hook
    claims-ingest  = var.enable_claims_ingest
  }
  lambda_on = { for k, v in local.lambdas : k => k if v }
  token_ssm = aws_ssm_parameter.secrets["databricks-token"]
  hook_ssm  = aws_ssm_parameter.secrets["promotion-hook-secret"]
}

data "archive_file" "fn" {
  for_each    = local.lambda_on
  type        = "zip"
  source_file = "${path.module}/../../lambda/${replace(each.key, "-", "_")}/handler.py"
  output_path = "${path.module}/.build/${each.key}.zip"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "fn" {
  for_each           = local.lambda_on
  name               = "${local.prefix}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "fn_logs" {
  for_each   = local.lambda_on
  role       = aws_iam_role.fn[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# 함수마다 최소 권한
data "aws_iam_policy_document" "fn" {
  for_each = local.lambda_on

  dynamic "statement" {
    for_each = each.key == "cost-guard" ? [1] : []
    content {
      actions   = ["eks:DescribeNodegroup", "eks:UpdateNodegroupConfig"]
      resources = ["arn:aws:eks:${var.region}:${local.account_id}:nodegroup/${local.prefix}-eks/default/*"]
    }
  }
  dynamic "statement" {
    for_each = contains(["cost-guard", "promotion-hook"], each.key) ? [1] : []
    content {
      actions   = ["ssm:GetParameter"]
      resources = each.key == "promotion-hook" ? [local.token_ssm.arn, local.hook_ssm.arn] : [local.token_ssm.arn]
    }
  }
  dynamic "statement" {
    for_each = each.key == "claims-ingest" ? [1] : []
    content {
      actions   = ["s3:GetObject"]
      resources = ["${aws_s3_bucket.data.arn}/inbox/*"]
    }
  }
  dynamic "statement" {
    for_each = each.key == "claims-ingest" ? [1] : []
    content {
      actions   = ["s3:PutObject"]
      resources = ["${aws_s3_bucket.data.arn}/validated/*", "${aws_s3_bucket.data.arn}/quarantine/*"]
    }
  }
  dynamic "statement" {
    for_each = each.key == "claims-ingest" ? [1] : []
    content {
      actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
      resources = [aws_sqs_queue.ingest[0].arn]
    }
  }
}

resource "aws_iam_role_policy" "fn" {
  for_each = local.lambda_on
  name     = "app"
  role     = aws_iam_role.fn[each.key].id
  policy   = data.aws_iam_policy_document.fn[each.key].json
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.lambda_on
  name              = "/aws/lambda/${local.prefix}-${each.key}"
  retention_in_days = 7
}

resource "aws_lambda_function" "fn" {
  for_each         = local.lambda_on
  function_name    = "${local.prefix}-${each.key}"
  role             = aws_iam_role.fn[each.key].arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "handler.handler"
  filename         = data.archive_file.fn[each.key].output_path
  source_code_hash = data.archive_file.fn[each.key].output_base64sha256
  memory_size      = 256
  timeout          = each.key == "claims-ingest" ? 120 : 30

  environment {
    variables = {
      EKS_CLUSTER       = "${local.prefix}-eks"
      EKS_NODEGROUP     = "default"
      DATABRICKS_HOST   = var.databricks_host
      TOKEN_PARAM       = local.token_ssm.name
      HOOK_SECRET_PARAM = local.hook_ssm.name
      UC_MODEL          = var.uc_model_name
      SERVING_ENDPOINT  = var.serving_endpoint_name
      CANARY_PERCENT    = tostring(var.canary_percent)
    }
  }
  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy_attachment.fn_logs]
}

# ---- cost-guard 트리거: 스케줄 + 예산 경보 SNS ----
resource "aws_cloudwatch_event_rule" "cost_guard" {
  count               = var.enable_cost_guard ? 1 : 0
  name                = "${local.prefix}-cost-guard"
  schedule_expression = var.cost_guard_cron
}

resource "aws_cloudwatch_event_target" "cost_guard" {
  count = var.enable_cost_guard ? 1 : 0
  rule  = aws_cloudwatch_event_rule.cost_guard[0].name
  arn   = aws_lambda_function.fn["cost-guard"].arn
}

resource "aws_lambda_permission" "cost_guard_events" {
  count         = var.enable_cost_guard ? 1 : 0
  statement_id  = "events"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["cost-guard"].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.cost_guard[0].arn
}

resource "aws_sns_topic" "budget" {
  name = "${local.prefix}-budget"
}

data "aws_iam_policy_document" "budget_topic" {
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.budget.arn]
    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }
  }
}

resource "aws_sns_topic_policy" "budget" {
  arn    = aws_sns_topic.budget.arn
  policy = data.aws_iam_policy_document.budget_topic.json
}

resource "aws_sns_topic_subscription" "cost_guard" {
  count     = var.enable_cost_guard ? 1 : 0
  topic_arn = aws_sns_topic.budget.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.fn["cost-guard"].arn
}

resource "aws_lambda_permission" "cost_guard_sns" {
  count         = var.enable_cost_guard ? 1 : 0
  statement_id  = "sns"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn["cost-guard"].function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.budget.arn
}

# ---- promotion-hook: Function URL (인증은 함수 안 Basic + SSM 비밀) ----
resource "aws_lambda_function_url" "promotion" {
  count              = var.enable_promotion_hook ? 1 : 0
  function_name      = aws_lambda_function.fn["promotion-hook"].function_name
  authorization_type = "NONE"
}

# ---- claims-ingest: S3 → SQS(+DLQ) → Lambda ----
resource "aws_sqs_queue" "ingest_dlq" {
  count                     = var.enable_claims_ingest ? 1 : 0
  name                      = "${local.prefix}-claims-ingest-dlq"
  message_retention_seconds = 1209600 # 14일
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "ingest" {
  count                      = var.enable_claims_ingest ? 1 : 0
  name                       = "${local.prefix}-claims-ingest"
  visibility_timeout_seconds = 720 # 함수 timeout 의 6배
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
      values   = [aws_s3_bucket.data.arn]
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
  bucket = aws_s3_bucket.data.id
  queue {
    queue_arn     = aws_sqs_queue.ingest[0].arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "inbox/"
    filter_suffix = ".jsonl"
  }
  depends_on = [aws_sqs_queue_policy.ingest]
}

resource "aws_lambda_event_source_mapping" "ingest" {
  count                   = var.enable_claims_ingest ? 1 : 0
  event_source_arn        = aws_sqs_queue.ingest[0].arn
  function_name           = aws_lambda_function.fn["claims-ingest"].arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]
}

# DLQ 에 메시지가 쌓이면 메일 (CloudWatch 알람 10개까지 무료)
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
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_sns_topic" "alerts" {
  name = "${local.prefix}-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
