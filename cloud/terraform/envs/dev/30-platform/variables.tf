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

variable "state_bucket" {
  description = "bootstrap 출력 상태 버킷 (다른 컴포넌트 상태 읽기)"
  type        = string
}

# ---- EKS ----
variable "enable_eks" {
  description = "EKS + 스팟 노드 (12시간 약 2~3달러)"
  type        = bool
  default     = false
}

variable "eks_version" {
  type    = string
  default = "1.33"
}

variable "eks_instance_types" {
  type    = list(string)
  default = ["t3.medium", "t3a.medium"]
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
  description = "kubectl 접근 허용 대역 (내 IP/32)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "eks_admin_principal_arns" {
  type    = list(string)
  default = []
}

# ---- Databricks ----
variable "enable_databricks" {
  description = "Databricks 워크스페이스(고객 관리형 VPC) + UC 저장소"
  type        = bool
  default     = false
}

variable "databricks_account_id" {
  type    = string
  default = "00000000-0000-0000-0000-000000000000"
}
