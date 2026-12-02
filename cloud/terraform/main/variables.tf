variable "region" {
  type    = string
  default = "ap-northeast-2"
}

variable "env" {
  type    = string
  default = "demo"
}

variable "owner" {
  description = "Owner 태그 값"
  type        = string
  default     = "mts-guardian"
}

variable "budget_limit_usd" {
  description = "월 비용 경보 기준(달러). 80%(실제)·100%(예측)에서 메일."
  type        = number
  default     = 20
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

# ---- 네트워크 ----
variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16" # kind(10.96)·Docker(172.17~) 와 겹치지 않게
}

variable "enable_hub" {
  description = "hub-spoke: Transit Gateway + Egress VPC(중앙 NAT). 켜면 시간당 약 0.2달러 (TGW 연결 2개 + NAT)"
  type        = bool
  default     = false
}

variable "hub_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

# ---- EKS (시연 때만) ----
variable "enable_eks" {
  description = "EKS 클러스터·노드·NAT. 켜면 시간당 약 0.25달러"
  type        = bool
  default     = false
}

variable "eks_version" {
  type    = string
  default = "1.33"
}

variable "eks_instance_types" {
  type    = list(string)
  default = ["t3.medium", "t3a.medium"] # 스팟 확보율을 위해 2종
}

variable "eks_spot" {
  type    = bool
  default = true
}

variable "eks_node_count" {
  type    = number
  default = 2
}

variable "eks_public_access_cidrs" {
  description = "kubectl 로 API 서버에 접근할 수 있는 대역 (내 IP/32 로 좁힌다)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "eks_admin_principal_arn" {
  description = "클러스터 관리자로 등록할 IAM 역할 ARN (Identity Center 관리자 역할)"
  type        = string
  default     = ""
}

# ---- Databricks on AWS ----
variable "enable_databricks_workspace" {
  description = "Databricks 워크스페이스(고객 관리형 VPC) + NAT"
  type        = bool
  default     = false
}

variable "databricks_account_id" {
  description = "Databricks 계정 ID (accounts.cloud.databricks.com 우측 상단)"
  type        = string
  default     = "00000000-0000-0000-0000-000000000000"
}

variable "databricks_host" {
  description = "워크스페이스 URL (Lambda 가 API 호출). 워크스페이스 생성 후 채운다"
  type        = string
  default     = ""
}

variable "serving_endpoint_name" {
  type    = string
  default = "claim-anomaly"
}

variable "uc_model_name" {
  description = "Unity Catalog 모델 전체 이름"
  type        = string
  default     = "mts.mts_guardian.claim_anomaly"
}

# ---- Lambda 운영 자동화 ----
variable "enable_cost_guard" {
  description = "매일 밤·예산 경보 때 EKS 노드 0대, Databricks 클러스터 종료"
  type        = bool
  default     = true
}

variable "cost_guard_cron" {
  description = "비용 안전장치 실행 시각 (UTC). 기본 23:00 KST"
  type        = string
  default     = "cron(0 14 * * ? *)"
}

variable "enable_promotion_hook" {
  description = "Databricks Job 웹훅 → champion 버전을 서빙 엔드포인트에 반영"
  type        = bool
  default     = true
}

variable "canary_percent" {
  description = "새 champion 에 처음 보낼 트래픽 비율. 0 이면 바로 100%"
  type        = number
  default     = 0
}

variable "enable_claims_ingest" {
  description = "S3 inbox/ 업로드 → SQS → 검증 Lambda"
  type        = bool
  default     = true
}
