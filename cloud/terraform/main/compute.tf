# 백엔드 API: Lambda 컨테이너 + Function URL (EKS·ALB·NAT 없이 무료 한도 안)
data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.prefix}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "api_logs" {
  role       = aws_iam_role.api.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# 최소 권한: 자기 큐·자기 파라미터·데이터 버킷만
data "aws_iam_policy_document" "api" {
  statement {
    actions   = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [for q in aws_sqs_queue.q : q.arn]
  }
  statement {
    actions   = ["ssm:GetParameter"]
    resources = [for p in aws_ssm_parameter.secrets : p.arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "app"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.prefix}-api"
  retention_in_days = 7
}

resource "aws_lambda_function" "api" {
  count         = var.enable_lambda ? 1 : 0
  function_name = "${local.prefix}-api"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:${var.api_image_tag}"
  architectures = ["arm64"]
  memory_size   = 512
  timeout       = 30
  environment {
    variables = {
      MTS_ENV           = var.env
      QUEUE_PREFIX      = local.prefix
      SSM_PREFIX        = "/${local.name}/${var.env}"
      REVIEW_SCORE_MODE = var.enable_model_serving ? "databricks" : "off"
    }
  }
  depends_on = [aws_cloudwatch_log_group.api]
}

resource "aws_lambda_function_url" "api" {
  count              = var.enable_lambda ? 1 : 0
  function_name      = aws_lambda_function.api[0].function_name
  authorization_type = "NONE" # 시연용. 앱 안에서 X-Role/토큰 검사
}

# 소비자 워커: 같은 이미지, SQS 트리거 (Kafka 소비자 대체)
resource "aws_lambda_event_source_mapping" "claims" {
  count            = var.enable_lambda ? 1 : 0
  event_source_arn = aws_sqs_queue.q["claims"].arn
  function_name    = aws_lambda_function.api[0].arn
  batch_size       = 10
}

data "aws_ssm_parameter" "db_password" {
  count           = var.enable_rds ? 1 : 0
  name            = aws_ssm_parameter.secrets["db-password"].name
  with_decryption = true
}

# DB: 기본 끔. 켜면 db.t4g.micro, 공개 접근 없음, 7일 백업 없이 (시연용)
resource "aws_db_instance" "pg" {
  count                   = var.enable_rds ? 1 : 0
  identifier              = "${local.prefix}-pg"
  engine                  = "postgres"
  engine_version          = "17"
  instance_class          = "db.t4g.micro"
  allocated_storage       = 20
  storage_encrypted       = true
  db_name                 = "mts"
  username                = "mts"
  password                = data.aws_ssm_parameter.db_password[0].value # 사용자가 넣은 실제 값
  publicly_accessible     = false
  skip_final_snapshot     = true
  backup_retention_period = 0
  deletion_protection     = false
}
