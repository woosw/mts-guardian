# 10-foundation: 계정 공통 기반 — 데이터 버킷, ECR, SSM 비밀값 자리, 예산 경보, 알림 토픽, GitHub OIDC.
# 비용: 거의 0. 다른 컴포넌트가 terraform_remote_state 로 출력을 읽는다.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  backend "s3" {
    key          = "dev/10-foundation.tfstate"
    region       = "ap-southeast-2"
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

# 역할 2개: plan(PR·main, 읽기 전용) / apply(GitHub Environment 승인 뒤에만, 관리자)
locals {
  # GitHub OIDC sub 는 저장소 설정에 따라 "repo:owner/name" 또는 변경 불가 형식 "repo:owner@<id>/name@<id>".
  # 변경 불가 형식은 저장소 이름을 재사용한 탈취를 막는다 → github_oidc_sub_prefix 로 지정.
  gha_prefix = var.github_oidc_sub_prefix != "" ? var.github_oidc_sub_prefix : "repo:${var.github_repo}"
  gha_subjects = var.github_repo == "" ? {} : {
    plan  = ["${local.gha_prefix}:pull_request", "${local.gha_prefix}:ref:refs/heads/main"]
    apply = ["${local.gha_prefix}:environment:${var.github_apply_environment}"]
  }
}

data "aws_iam_policy_document" "gha_assume" {
  for_each = local.gha_subjects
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
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = each.value
    }
  }
}

resource "aws_iam_role" "gha" {
  for_each             = local.gha_subjects
  name                 = "${local.prefix}-github-${each.key}"
  assume_role_policy   = data.aws_iam_policy_document.gha_assume[each.key].json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "gha" {
  for_each = local.gha_subjects
  role     = aws_iam_role.gha[each.key].name
  # plan: 읽기만. apply: IAM 역할까지 만들어야 해서 관리자 (승인된 Environment 에서만 맡을 수 있음)
  policy_arn = each.key == "plan" ? "arn:aws:iam::aws:policy/ReadOnlyAccess" : "arn:aws:iam::aws:policy/AdministratorAccess"
}

# plan 도 상태 잠금 파일(.tflock)은 만들고 지운다
resource "aws_iam_role_policy" "gha_plan_lock" {
  count = var.github_repo == "" ? 0 : 1
  name  = "tfstate-lock"
  role  = aws_iam_role.gha["plan"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:PutObject", "s3:DeleteObject"]
      Resource = "arn:aws:s3:::${var.project}-tfstate-${local.account_id}/*.tflock"
    }]
  })
}
