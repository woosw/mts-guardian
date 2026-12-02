# GitHub Actions → AWS: 장기 액세스 키 없이 OIDC 로 역할을 빌린다.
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

# 배포에 필요한 범위: ECR 푸시, Lambda 이미지 교체, 상태 버킷 읽기·쓰기.
# (terraform apply 전체 권한은 넓으므로 처음엔 사람이 apply 하고, CI 는 plan + 이미지 배포만 맡긴다)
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
  statement { # 배포 단계에서 kubeconfig 를 받기 위해 (클러스터 안 권한은 액세스 엔트리로 따로)
    actions   = ["eks:DescribeCluster"]
    resources = ["arn:aws:eks:${var.region}:${local.account_id}:cluster/${local.prefix}-eks"]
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
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess" # terraform plan 용
}
