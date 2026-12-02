variable "region" {
  type    = string
  default = "ap-northeast-2"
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
