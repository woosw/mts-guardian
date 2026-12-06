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

variable "alert_email" {
  description = "예산·운영 알림 메일 (tfvars 로만, 커밋 금지)"
  type        = string
}

variable "budget_limit_usd" {
  type    = number
  default = 20
}

variable "ecr_repositories" {
  type    = list(string)
  default = ["backend", "frontend"]
}

variable "ecr_keep_images" {
  type    = number
  default = 5
}

variable "secret_names" {
  type    = list(string)
  default = ["databricks-token", "promotion-hook-secret", "llm-api-key", "db-password"]
}

variable "github_repo" {
  description = "OIDC 배포 허용 저장소 owner/name. 비우면 만들지 않음"
  type        = string
  default     = ""
}

variable "github_apply_environment" {
  description = "apply 역할을 맡을 수 있는 GitHub Environment (승인자 지정)"
  type        = string
  default     = "dev"
}

variable "enable_access_analyzer" {
  type    = bool
  default = true
}

variable "enable_cloudtrail" {
  description = "관리 이벤트 추적 → S3 (저장 비용만)"
  type        = bool
  default     = true
}

variable "enable_guardduty" {
  description = "첫 30일 무료, 이후 과금. 시연 뒤 false"
  type        = bool
  default     = true
}

variable "audit_log_retention_days" {
  type    = number
  default = 90
}
variable "github_oidc_sub_prefix" {
  description = "OIDC sub 접두사. 비우면 repo:<github_repo>. 확인: gh api repos/<owner>/<repo>/actions/oidc/customization/sub"
  type        = string
  default     = ""
}
