# 워크스페이스 안 자원: UC 스키마·볼륨, 학습 Job(KFP 대체), Model Serving(KServe 대체), 승격 웹훅.
# main 스택이 워크스페이스를 만든 뒤 apply 한다. 인증: DATABRICKS_HOST + DATABRICKS_CLIENT_ID/SECRET
terraform {
  required_version = ">= 1.10"
  required_providers {
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
  }
  backend "s3" {
    key          = "workspace/terraform.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "databricks" {}

variable "catalog" {
  description = "새로 만들 UC 카탈로그 (관리 저장소 = UC 버킷)"
  type        = string
  default     = "mts"
}

variable "uc_role_arn" {
  description = "main 출력 uc_storage.role_arn"
  type        = string
}

variable "uc_bucket" {
  description = "main 출력 uc_storage.uc_bucket"
  type        = string
}

variable "data_bucket" {
  description = "main 출력 uc_storage.data_bucket (validated/ 를 읽기 전용으로 연결)"
  type        = string
}

variable "training_repo_path" {
  description = "학습 코드 Git 폴더 (예: /Workspace/Users/<me>/mts-guardian)"
  type        = string
}

variable "promotion_hook_url" {
  description = "main 스택 출력 promotion_hook_url. 비우면 웹훅 없음"
  type        = string
  default     = ""
}

variable "promotion_hook_secret" {
  description = "웹훅 Basic 인증 비밀번호 (SSM promotion-hook-secret 과 같은 값, TF_VAR 로만 전달)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "serving_initial_version" {
  description = "엔드포인트를 처음 만들 때 서빙할 모델 버전 (이후엔 승격 Lambda 가 바꾼다)"
  type        = string
  default     = "1"
}

variable "enable_serving" {
  description = "모델 v1 이 등록된 뒤 true (없는 버전으로는 엔드포인트를 만들 수 없음)"
  type        = bool
  default     = false
}

locals {
  schema = "mts_guardian"
  model  = "${var.catalog}.${local.schema}.claim_anomaly"
}

# S3 연결: IAM 역할 → storage credential → external location
resource "databricks_storage_credential" "uc" {
  name = "mts-uc-access"
  aws_iam_role {
    role_arn = var.uc_role_arn
  }
  comment = "main 스택 IAM 역할 (UC 버킷 RW, 데이터 버킷 validated/ RO)"
}

resource "databricks_external_location" "uc" {
  name            = "mts-uc"
  url             = "s3://${var.uc_bucket}/"
  credential_name = databricks_storage_credential.uc.name
  comment         = "카탈로그 관리 저장소"
}

resource "databricks_external_location" "validated" {
  name            = "mts-validated-claims"
  url             = "s3://${var.data_bucket}/validated/"
  credential_name = databricks_storage_credential.uc.name
  read_only       = true
  comment         = "claims-ingest Lambda 가 검증한 청구 jsonl"
}

# 카탈로그: 테이블·볼륨·모델 파일·추론 테이블이 UC 버킷에 저장된다
resource "databricks_catalog" "mts" {
  name           = var.catalog
  storage_root   = "s3://${var.uc_bucket}/catalog"
  comment        = "MTS Guardian (Terraform 관리)"
  force_destroy  = true
  isolation_mode = "OPEN"
  depends_on     = [databricks_external_location.uc]
}

resource "databricks_schema" "mts" {
  catalog_name = databricks_catalog.mts.name
  name         = local.schema
  comment      = "MTS Guardian 합성 데이터·모델 (Terraform 관리)"
}

resource "databricks_volume" "raw" {
  catalog_name = databricks_catalog.mts.name
  schema_name  = databricks_schema.mts.name
  name         = "raw"
  volume_type  = "MANAGED"
  comment      = "데이터 공장 원본 jsonl"
}

# 승격 웹훅 목적지 (Job 성공 시 Lambda Function URL 호출)
resource "databricks_notification_destination" "promotion" {
  count        = var.promotion_hook_url == "" ? 0 : 1
  display_name = "mts-promotion-hook"
  config {
    generic_webhook {
      url      = var.promotion_hook_url
      username = "databricks"
      password = var.promotion_hook_secret
    }
  }
}

# KFP 대체: 분할 → 학습·선택(Optuna) → 평가·등록. 서버리스 Job, 주 1회(기본 일시정지)
resource "databricks_job" "claim_anomaly" {
  name = "mts-claim-anomaly-train"

  schedule {
    quartz_cron_expression = "0 0 3 ? * MON"
    timezone_id            = "Asia/Seoul"
    pause_status           = "PAUSED"
  }

  parameter {
    name    = "catalog"
    default = var.catalog
  }
  parameter {
    name    = "schema"
    default = local.schema
  }

  task {
    task_key = "make_splits"
    notebook_task {
      notebook_path = "${var.training_repo_path}/ml/databricks/01_make_splits"
    }
  }
  task {
    task_key = "train_select"
    depends_on { task_key = "make_splits" }
    notebook_task {
      notebook_path = "${var.training_repo_path}/ml/databricks/02_train_select"
    }
  }
  task {
    task_key = "evaluate_register"
    depends_on { task_key = "train_select" }
    notebook_task {
      notebook_path = "${var.training_repo_path}/ml/databricks/03_evaluate_register"
    }
  }

  dynamic "webhook_notifications" {
    for_each = var.promotion_hook_url == "" ? [] : [1]
    content {
      on_success { id = databricks_notification_destination.promotion[0].id }
    }
  }
}

# KServe 대체: UC 모델 서빙, 0까지 축소. 버전은 승격 Lambda 가 바꾸므로 Terraform 은 무시
resource "databricks_model_serving" "claim_anomaly" {
  count = var.enable_serving ? 1 : 0
  name  = "claim-anomaly"
  config {
    served_entities {
      name                  = "champion"
      entity_name           = local.model
      entity_version        = var.serving_initial_version
      workload_size         = "Small"
      scale_to_zero_enabled = true
    }
    auto_capture_config { # 추론 테이블 (Grafana 의 KServe 지표 대체)
      catalog_name      = var.catalog
      schema_name       = local.schema
      table_name_prefix = "claim_anomaly_serving"
    }
  }
  lifecycle { ignore_changes = [config] }
}

output "job_id" {
  value = databricks_job.claim_anomaly.id
}

output "model_name" {
  value = local.model
}
