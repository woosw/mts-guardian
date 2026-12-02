# 50-databricks: 워크스페이스 안 자원 — S3 연결(storage credential·external location), 카탈로그·스키마·볼륨,
# 학습 Job(KFP 대체), Model Serving(KServe 대체), 승격 웹훅.
# 읽는 상태: 30-platform(uc_storage), 40-ops(promotion_hook_url).
# 인증: DATABRICKS_HOST(=30-platform 출력 databricks_workspace_url) + DATABRICKS_CLIENT_ID/SECRET
terraform {
  required_version = ">= 1.10"
  required_providers {
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
  }
  backend "s3" {
    key          = "dev/50-databricks.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "databricks" {}

data "terraform_remote_state" "platform" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/30-platform.tfstate", region = var.region }
}

data "terraform_remote_state" "ops" {
  backend = "s3"
  config  = { bucket = var.state_bucket, key = "${var.env}/40-ops.tfstate", region = var.region }
}

locals {
  uc       = data.terraform_remote_state.platform.outputs.uc_storage
  hook_url = coalesce(try(data.terraform_remote_state.ops.outputs.promotion_hook_url, null), "-")
  hook_on  = local.hook_url != "-"
  model    = "${var.catalog}.${var.schema}.claim_anomaly"
}

check "platform_ready" {
  assert {
    condition     = local.uc != null
    error_message = "30-platform 에서 enable_databricks = true 로 apply 한 뒤 실행하세요."
  }
}

# ---- S3 연결: IAM 역할 → storage credential → external location ----
resource "databricks_storage_credential" "uc" {
  name = "${var.name_prefix}-uc-access"
  aws_iam_role {
    role_arn = local.uc.role_arn
  }
  comment = "UC 버킷 RW, 데이터 버킷 validated/ RO"
}

resource "databricks_external_location" "uc" {
  name            = "${var.name_prefix}-uc"
  url             = "s3://${local.uc.uc_bucket}/"
  credential_name = databricks_storage_credential.uc.name
  comment         = "카탈로그 관리 저장소"
}

resource "databricks_external_location" "validated" {
  name            = "${var.name_prefix}-validated-claims"
  url             = "s3://${local.uc.data_bucket}/validated/"
  credential_name = databricks_storage_credential.uc.name
  read_only       = true
  comment         = "claims-ingest Lambda 가 검증한 청구 jsonl"
}

# ---- 카탈로그 (테이블·볼륨·모델 파일·추론 테이블이 UC 버킷에) ----
resource "databricks_catalog" "this" {
  name           = var.catalog
  storage_root   = "s3://${local.uc.uc_bucket}/catalog"
  comment        = "Terraform 관리"
  force_destroy  = true
  isolation_mode = "OPEN"
  depends_on     = [databricks_external_location.uc]
}

resource "databricks_schema" "this" {
  catalog_name = databricks_catalog.this.name
  name         = var.schema
  comment      = "합성 데이터·모델"
}

resource "databricks_volume" "raw" {
  catalog_name = databricks_catalog.this.name
  schema_name  = databricks_schema.this.name
  name         = "raw"
  volume_type  = "MANAGED"
  comment      = "데이터 공장 원본 jsonl"
}

# ---- 승격 웹훅 ----
resource "databricks_notification_destination" "promotion" {
  count        = local.hook_on ? 1 : 0
  display_name = "${var.name_prefix}-promotion-hook"
  config {
    generic_webhook {
      url      = local.hook_url
      username = "databricks"
      password = var.promotion_hook_secret
    }
  }
}

# ---- 학습 Job (KFP 대체): 분할 → 학습·선택 → 평가·등록, 서버리스, 주 1회(기본 일시정지) ----
resource "databricks_job" "train" {
  name = "${var.name_prefix}-claim-anomaly-train"

  schedule {
    quartz_cron_expression = var.train_cron
    timezone_id            = "Asia/Seoul"
    pause_status           = "PAUSED"
  }

  parameter {
    name    = "catalog"
    default = var.catalog
  }
  parameter {
    name    = "schema"
    default = var.schema
  }

  dynamic "task" {
    for_each = var.train_tasks
    content {
      task_key = task.value
      dynamic "depends_on" {
        for_each = task.key == 0 ? [] : [var.train_tasks[task.key - 1]]
        content { task_key = depends_on.value }
      }
      notebook_task {
        notebook_path = "${var.training_repo_path}/ml/databricks/${format("%02d", task.key + 1)}_${task.value}"
      }
    }
  }

  dynamic "webhook_notifications" {
    for_each = local.hook_on ? [1] : []
    content {
      on_success { id = databricks_notification_destination.promotion[0].id }
    }
  }
}

# ---- Model Serving (KServe 대체): 0까지 축소, 버전은 승격 Lambda 가 관리 ----
resource "databricks_model_serving" "this" {
  count = var.enable_serving ? 1 : 0
  name  = var.serving_endpoint_name
  config {
    served_entities {
      name                  = "champion"
      entity_name           = local.model
      entity_version        = var.serving_initial_version
      workload_size         = "Small"
      scale_to_zero_enabled = true
    }
    auto_capture_config { # 추론 테이블
      catalog_name      = var.catalog
      schema_name       = var.schema
      table_name_prefix = "claim_anomaly_serving"
    }
  }
  lifecycle { ignore_changes = [config] }
  depends_on = [databricks_schema.this]
}
