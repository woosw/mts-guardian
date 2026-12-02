variable "region" {
  type    = string
  default = "ap-northeast-2"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "state_bucket" {
  type = string
}

variable "name_prefix" {
  description = "Databricks 객체 이름 접두사"
  type        = string
  default     = "mts"
}

variable "catalog" {
  type    = string
  default = "mts"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.catalog))
    error_message = "UC 이름은 소문자·숫자·밑줄만 (하이픈 불가)."
  }
}

variable "schema" {
  type    = string
  default = "mts_guardian"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.schema))
    error_message = "UC 이름은 소문자·숫자·밑줄만 (하이픈 불가)."
  }
}

variable "training_repo_path" {
  description = "학습 코드 Git 폴더 (예: /Workspace/Users/<me>/mts-guardian)"
  type        = string
}

variable "train_tasks" {
  description = "순서대로 실행할 노트북 (ml/databricks/NN_<이름>)"
  type        = list(string)
  default     = ["make_splits", "train_select", "evaluate_register"]
}

variable "train_cron" {
  type    = string
  default = "0 0 3 ? * MON"
}

variable "promotion_hook_secret" {
  description = "웹훅 Basic 인증 비밀번호 (SSM promotion-hook-secret 과 같은 값, TF_VAR_promotion_hook_secret 로만)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "enable_serving" {
  description = "모델 v1 등록 후 true"
  type        = bool
  default     = false
}

variable "serving_endpoint_name" {
  type    = string
  default = "claim-anomaly"
}

variable "serving_initial_version" {
  type    = string
  default = "1"
}
