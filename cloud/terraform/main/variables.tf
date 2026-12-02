variable "region" {
  type    = string
  default = "ap-northeast-2"
}

variable "env" {
  type    = string
  default = "demo"
}

variable "budget_limit_usd" {
  description = "월 비용 경보 기준(달러). 80%·100%에서 메일."
  type        = number
  default     = 1
}

variable "alert_email" {
  description = "예산·알람 메일 주소 (tfvars 로만 넘기고 커밋하지 않는다)"
  type        = string
}

variable "github_repo" {
  description = "OIDC 로 배포를 허용할 GitHub 저장소 owner/name. 비우면 OIDC 역할을 만들지 않는다."
  type        = string
  default     = ""
}

# ---- 비용이 드는 자원은 기본 꺼 둔다 ----
variable "enable_lambda" {
  description = "백엔드 이미지를 ECR 에 푸시한 뒤 true"
  type        = bool
  default     = false
}

variable "api_image_tag" {
  type    = string
  default = "latest"
}

variable "enable_rds" {
  description = "RDS PostgreSQL db.t4g.micro (크레딧 소모 → 시연 때만)"
  type        = bool
  default     = false
}

variable "enable_databricks" {
  description = "Databricks 워크스페이스·토큰이 준비되면 true"
  type        = bool
  default     = false
}

variable "enable_model_serving" {
  description = "Databricks Model Serving 엔드포인트 (Free Edition 허용 여부 확인 후)"
  type        = bool
  default     = false
}

variable "databricks_catalog" {
  description = "Free Edition 기본 카탈로그"
  type        = string
  default     = "workspace"
}

variable "training_repo_path" {
  description = "학습 코드가 있는 Databricks Git 폴더 경로 (예: /Workspace/Users/<me>/mts-guardian)"
  type        = string
  default     = ""
}
