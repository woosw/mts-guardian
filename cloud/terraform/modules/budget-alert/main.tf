# 월 예산 경보: 실제 비용 warn_percent% → 메일, 예측 100% → 메일 + SNS(자동화 연결용)
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.0" }
  }
}

variable "name" { type = string }

variable "limit_usd" {
  type = number
  validation {
    condition     = var.limit_usd > 0
    error_message = "limit_usd 는 0보다 커야 합니다."
  }
}

variable "emails" {
  type = list(string)
  validation {
    condition     = length(var.emails) > 0
    error_message = "경보 메일 주소가 하나 이상 필요합니다."
  }
}

variable "warn_percent" {
  type    = number
  default = 80
}

variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_sns_topic" "this" {
  name = "${var.name}-budget"
  tags = var.tags
}

data "aws_iam_policy_document" "topic" {
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.this.arn]
    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }
  }
}

resource "aws_sns_topic_policy" "this" {
  arn    = aws_sns_topic.this.arn
  policy = data.aws_iam_policy_document.topic.json
}

resource "aws_budgets_budget" "this" {
  name         = "${var.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = var.warn_percent
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = var.emails
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = var.emails
    subscriber_sns_topic_arns  = [aws_sns_topic.this.arn]
  }

  depends_on = [aws_sns_topic_policy.this]
}

output "sns_topic_arn" {
  description = "예측 100% 초과 시 발행되는 토픽 (Lambda 등을 구독시킨다)"
  value       = aws_sns_topic.this.arn
}
