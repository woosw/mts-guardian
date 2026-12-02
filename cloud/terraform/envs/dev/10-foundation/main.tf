# 10-foundation: 계정 공통 기반 — 데이터 버킷, ECR, SSM 비밀값 자리, 예산 경보, 알림 토픽, GitHub OIDC.
# 비용: 거의 0. 다른 컴포넌트가 terraform_remote_state 로 출력을 읽는다.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  backend "s3" {
    key          = "dev/10-foundation.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = local.tags }
}

data "aws_caller_identity" "me" {}

locals {
  prefix     = "${var.project}-${var.env}"
  account_id = data.aws_caller_identity.me.account_id
  tags       = { Project = var.project, Env = var.env, ManagedBy = "terraform", Owner = var.owner, Component = "10-foundation" }
}

# 데이터 버킷: inbox/ → (claims-ingest) → validated/ · quarantine/
module "data_bucket" {
  source          = "../../../modules/s3-bucket"
  name            = "${local.prefix}-data-${local.account_id}"
  force_destroy   = true
  expire_prefixes = { "quarantine/" = 30, "tmp/" = 7 }
}

resource "aws_ecr_repository" "app" {
  for_each             = toset(var.ecr_repositories)
  name                 = "${var.project}/${each.key}"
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
      description  = "keep last ${var.ecr_keep_images}"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = var.ecr_keep_images }
      action       = { type = "expire" }
    }]
  })
}

# 비밀값 자리 (값은 CLI 로: aws ssm put-parameter --overwrite --type SecureString ...)
resource "aws_ssm_parameter" "secrets" {
  for_each = toset(var.secret_names)
  name     = "/${var.project}/${var.env}/${each.key}"
  type     = "SecureString"
  value    = "CHANGE_ME"
  lifecycle { ignore_changes = [value] }
}

module "budget" {
  source    = "../../../modules/budget-alert"
  name      = local.prefix
  limit_usd = var.budget_limit_usd
  emails    = [var.alert_email]
}

# 운영 알림 (DLQ 등 CloudWatch 알람 대상)
resource "aws_sns_topic" "alerts" {
  name = "${local.prefix}-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# ---- GitHub Actions OIDC (장기 키 없음) ----
resource "aws_iam_openid_connect_provider" "github" {
  count          = var.github_repo == "" ? 0 : 1
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "gha_assume" {
  count = var.github_repo == "" ? 0 : 1
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github[0].arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:ref:refs/heads/main", "repo:${var.github_repo}:pull_request"]
    }
  }
}

resource "aws_iam_role" "gha" {
  count              = var.github_repo == "" ? 0 : 1
  name               = "${local.prefix}-github-actions"
  assume_role_policy = data.aws_iam_policy_document.gha_assume[0].json
}

data "aws_iam_policy_document" "gha" {
  count = var.github_repo == "" ? 0 : 1
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    actions = ["ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
    "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage"]
    resources = [for r in aws_ecr_repository.app : r.arn]
  }
  statement {
    actions   = ["eks:DescribeCluster"]
    resources = ["arn:aws:eks:${var.region}:${local.account_id}:cluster/${local.prefix}-*"]
  }
}

resource "aws_iam_role_policy" "gha" {
  count  = var.github_repo == "" ? 0 : 1
  name   = "deploy"
  role   = aws_iam_role.gha[0].id
  policy = data.aws_iam_policy_document.gha[0].json
}

resource "aws_iam_role_policy_attachment" "gha_readonly" {
  count      = var.github_repo == "" ? 0 : 1
  role       = aws_iam_role.gha[0].name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess" # PR 의 terraform plan 용
}
