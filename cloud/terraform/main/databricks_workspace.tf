# Databricks on AWS 워크스페이스 (고객 관리형 VPC). 계정 API 로 만든다.
# 워크스페이스 안의 자원(스키마·Job·서빙)은 ../workspace 스택에서 따로 관리한다
# (워크스페이스 URL 이 생긴 뒤에야 그 프로바이더를 설정할 수 있어서).
locals {
  dbx = var.enable_databricks_workspace ? 1 : 0
}

# 1) 교차 계정 IAM 역할: Databricks 제어 영역이 내 계정에 클러스터 EC2 를 띄운다
data "databricks_aws_assume_role_policy" "this" {
  count       = local.dbx
  provider    = databricks.mws
  external_id = var.databricks_account_id
}

data "databricks_aws_crossaccount_policy" "this" {
  count       = local.dbx
  provider    = databricks.mws
  policy_type = "customer" # 고객 관리형 VPC 용 (VPC 생성 권한 없음)
}

resource "aws_iam_role" "dbx_cross" {
  count              = local.dbx
  name               = "${local.prefix}-dbx-crossaccount"
  assume_role_policy = data.databricks_aws_assume_role_policy.this[0].json
}

resource "aws_iam_role_policy" "dbx_cross" {
  count  = local.dbx
  name   = "databricks"
  role   = aws_iam_role.dbx_cross[0].id
  policy = data.databricks_aws_crossaccount_policy.this[0].json
}

resource "databricks_mws_credentials" "this" {
  count            = local.dbx
  provider         = databricks.mws
  credentials_name = "${local.prefix}-creds"
  role_arn         = aws_iam_role.dbx_cross[0].arn
}

# 2) 워크스페이스 루트 버킷
resource "aws_s3_bucket" "dbx_root" {
  count         = local.dbx
  bucket        = "${local.prefix}-dbx-root-${local.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "dbx_root" {
  count                   = local.dbx
  bucket                  = aws_s3_bucket.dbx_root[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "databricks_aws_bucket_policy" "this" {
  count    = local.dbx
  provider = databricks.mws
  bucket   = aws_s3_bucket.dbx_root[0].bucket
}

resource "aws_s3_bucket_policy" "dbx_root" {
  count      = local.dbx
  bucket     = aws_s3_bucket.dbx_root[0].id
  policy     = data.databricks_aws_bucket_policy.this[0].json
  depends_on = [aws_s3_bucket_public_access_block.dbx_root]
}

resource "databricks_mws_storage_configurations" "this" {
  count                      = local.dbx
  provider                   = databricks.mws
  account_id                 = var.databricks_account_id
  storage_configuration_name = "${local.prefix}-storage"
  bucket_name                = aws_s3_bucket.dbx_root[0].bucket
}

# 3) 네트워크: dbx 서브넷 2개 + 노드끼리 모든 포트 허용하는 보안 그룹
resource "aws_security_group" "dbx" {
  count       = local.dbx
  name        = "${local.prefix}-dbx"
  description = "Databricks classic compute"
  vpc_id      = module.spoke.vpc_id

  ingress {
    description = "intra-cluster"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    self        = true
  }
  egress {
    description = "control plane, S3, PyPI (via NAT)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = { Name = "${local.prefix}-dbx" }
}

resource "databricks_mws_networks" "this" {
  count              = local.dbx
  provider           = databricks.mws
  account_id         = var.databricks_account_id
  network_name       = "${local.prefix}-network"
  vpc_id             = module.spoke.vpc_id
  subnet_ids         = module.spoke.dbx_subnet_ids
  security_group_ids = [aws_security_group.dbx[0].id]
}

# 4) 워크스페이스
resource "databricks_mws_workspaces" "this" {
  count                    = local.dbx
  provider                 = databricks.mws
  account_id               = var.databricks_account_id
  workspace_name           = local.prefix
  aws_region               = var.region
  credentials_id           = databricks_mws_credentials.this[0].credentials_id
  storage_configuration_id = databricks_mws_storage_configurations.this[0].storage_configuration_id
  network_id               = databricks_mws_networks.this[0].network_id

  # 교차 계정 역할 정책이 전파되기 전에 만들면 실패할 수 있다 → 실패 시 apply 재실행
  depends_on = [aws_iam_role_policy.dbx_cross, aws_s3_bucket_policy.dbx_root, module.spoke, module.hub]
}
