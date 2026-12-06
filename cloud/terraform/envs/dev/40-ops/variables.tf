variable "region" {
  type    = string
  default = "ap-southeast-2"
}

variable "project" {
  type    = string
  default = "mts-guardian"
}

variable "env" {
  type    = string
  default = "dev"
}

variable "owner" {
  type    = string
  default = "mts-guardian"
}

variable "state_bucket" {
  type = string
}

variable "databricks_host" {
  description = "30-platform 에 워크스페이스가 없을 때 직접 지정 (예: 기존 워크스페이스)"
  type        = string
  default     = ""
}

variable "enable_cost_guard" {
  type    = bool
  default = true
}

variable "cost_guard_cron" {
  description = "UTC 기준. 기본 23:00 KST"
  type        = string
  default     = "cron(0 14 * * ? *)"
}

variable "enable_promotion_hook" {
  type    = bool
  default = true
}

variable "uc_model_name" {
  type    = string
  default = "mts.mts_guardian.claim_anomaly"
}

variable "serving_endpoint_name" {
  type    = string
  default = "claim-anomaly"
}

variable "canary_percent" {
  type    = number
  default = 0
  validation {
    condition     = var.canary_percent >= 0 && var.canary_percent <= 100
    error_message = "canary_percent 는 0~100 입니다."
  }
}

variable "enable_claims_ingest" {
  type    = bool
  default = true
}
