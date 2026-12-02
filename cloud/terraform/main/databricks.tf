# Databricks 워크스페이스 안 자원 (Free Edition: 서버리스만, 워크스페이스는 웹 가입으로 생성)
resource "databricks_schema" "mts" {
  count        = var.enable_databricks ? 1 : 0
  catalog_name = var.databricks_catalog
  name         = "mts_guardian"
  comment      = "MTS Guardian 합성 데이터·모델 (Terraform 관리)"
}

resource "databricks_volume" "raw" {
  count        = var.enable_databricks ? 1 : 0
  catalog_name = var.databricks_catalog
  schema_name  = databricks_schema.mts[0].name
  name         = "raw"
  volume_type  = "MANAGED"
  comment      = "데이터 공장 원본 jsonl"
}

# KFP 파이프라인 대체: 데이터 생성 → 학습·선택 → 평가·등록 (서버리스 Job, 주 1회)
# 코드는 Git 폴더(training_repo_path)의 ml/databricks/ 노트북·스크립트 (2단계에서 이식)
resource "databricks_job" "claim_anomaly" {
  count = var.enable_databricks && var.training_repo_path != "" ? 1 : 0
  name  = "mts-claim-anomaly-train"

  schedule {
    quartz_cron_expression = "0 0 3 ? * MON"
    timezone_id            = "Asia/Seoul"
    pause_status           = "PAUSED" # 시연 때만 켠다
  }

  parameter {
    name    = "catalog"
    default = var.databricks_catalog
  }
  parameter {
    name    = "schema"
    default = "mts_guardian"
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
}

# KServe 대체 (선택): UC 모델 champion 버전을 서빙, 0까지 축소
resource "databricks_model_serving" "claim_anomaly" {
  count = var.enable_databricks && var.enable_model_serving ? 1 : 0
  name  = "claim-anomaly"
  config {
    served_entities {
      entity_name           = "${var.databricks_catalog}.mts_guardian.claim_anomaly"
      entity_version        = "1"
      workload_size         = "Small"
      scale_to_zero_enabled = true
    }
  }
}
