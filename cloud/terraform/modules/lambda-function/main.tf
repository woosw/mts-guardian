# Lambda 함수 1개: 코드 폴더 zip, 실행 역할(로그 + 주어진 정책), 로그 그룹, (선택) Function URL
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = ">= 6.0" }
    archive = { source = "hashicorp/archive", version = ">= 2.4" }
  }
}

variable "name" { type = string }

variable "source_dir" {
  description = "함수 코드 폴더 (zip 으로 묶음)"
  type        = string
}

variable "handler" {
  type    = string
  default = "handler.handler"
}

variable "runtime" {
  type    = string
  default = "python3.12"
}

variable "architecture" {
  type    = string
  default = "arm64"
  validation {
    condition     = contains(["arm64", "x86_64"], var.architecture)
    error_message = "architecture 는 arm64 또는 x86_64 입니다."
  }
}

variable "memory_size" {
  type    = number
  default = 256
}

variable "timeout" {
  type    = number
  default = 30
  validation {
    condition     = var.timeout >= 1 && var.timeout <= 900
    error_message = "timeout 은 1~900초입니다."
  }
}

variable "environment" {
  type    = map(string)
  default = {}
}

variable "policy_json" {
  description = "함수 권한 정책 (attach_policy = true 일 때 필수)"
  type        = string
  default     = null
}

# count 는 plan 시점에 알아야 한다. 정책 JSON 에 아직 없는 자원 ARN 이 들어가면 null 비교가 불가능하므로 별도 bool.
variable "attach_policy" {
  description = "policy_json 을 실행 역할에 붙일지 (false 면 로그 권한만)"
  type        = bool
  default     = true
}

variable "log_retention_days" {
  type    = number
  default = 7
}

variable "function_url" {
  description = "null | \"NONE\" | \"AWS_IAM\""
  type        = string
  default     = null
  validation {
    condition     = var.function_url == null || contains(["NONE", "AWS_IAM"], coalesce(var.function_url, "NONE"))
    error_message = "function_url 은 null, NONE, AWS_IAM 중 하나입니다."
  }
}

variable "build_dir" {
  description = "zip 산출물 폴더 (git 에서 제외할 것)"
  type        = string
  default     = ".build"
}

variable "tags" {
  type    = map(string)
  default = {}
}

data "archive_file" "this" {
  type        = "zip"
  source_dir  = var.source_dir
  output_path = "${var.build_dir}/${var.name}.zip"
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  name               = var.name
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.this.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "this" {
  count  = var.attach_policy ? 1 : 0
  name   = "app"
  role   = aws_iam_role.this.id
  policy = var.policy_json

  lifecycle {
    precondition {
      condition     = var.policy_json != null
      error_message = "attach_policy = true 이면 policy_json 이 필요합니다."
    }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = var.log_retention_days
  tags              = var.tags
}

resource "aws_lambda_function" "this" {
  function_name    = var.name
  role             = aws_iam_role.this.arn
  runtime          = var.runtime
  architectures    = [var.architecture]
  handler          = var.handler
  filename         = data.archive_file.this.output_path
  source_code_hash = data.archive_file.this.output_base64sha256
  memory_size      = var.memory_size
  timeout          = var.timeout
  tags             = var.tags

  dynamic "environment" {
    for_each = length(var.environment) > 0 ? [1] : []
    content { variables = var.environment }
  }

  depends_on = [aws_cloudwatch_log_group.this, aws_iam_role_policy_attachment.logs]
}

resource "aws_lambda_function_url" "this" {
  count              = var.function_url == null ? 0 : 1
  function_name      = aws_lambda_function.this.function_name
  authorization_type = var.function_url
}

output "arn" { value = aws_lambda_function.this.arn }
output "name" { value = aws_lambda_function.this.function_name }
output "role_name" { value = aws_iam_role.this.name }
output "function_url" { value = try(aws_lambda_function_url.this[0].function_url, null) }
