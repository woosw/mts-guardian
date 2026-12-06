variable "name" {
  description = "클러스터 이름 (IAM 역할 이름 접두사로도 씀)"
  type        = string
}

variable "kubernetes_version" {
  type    = string
  default = "1.33"
}

variable "subnet_ids" {
  description = "노드·컨트롤 플레인 ENI 서브넷 (영역 2개 이상)"
  type        = list(string)
  validation {
    condition     = length(var.subnet_ids) >= 2
    error_message = "EKS 는 서로 다른 영역의 서브넷이 2개 이상 필요합니다."
  }
}

variable "public_access_cidrs" {
  description = "API 서버 공개 접근 허용 대역. 빈 목록이면 공개 엔드포인트 끔"
  type        = list(string)
  default     = []
}

variable "node_groups" {
  type = map(object({
    instance_types = list(string)
    capacity_type  = optional(string, "ON_DEMAND")
    desired_size   = number
    min_size       = optional(number, 0)
    max_size       = number
    disk_size      = optional(number, 30)
    labels         = optional(map(string), {})
  }))
  validation {
    condition     = alltrue([for g in values(var.node_groups) : contains(["ON_DEMAND", "SPOT"], g.capacity_type)])
    error_message = "capacity_type 은 ON_DEMAND 또는 SPOT 입니다."
  }
  validation {
    condition     = alltrue([for g in values(var.node_groups) : g.min_size <= g.desired_size && g.desired_size <= g.max_size])
    error_message = "min_size <= desired_size <= max_size 이어야 합니다."
  }
}

variable "vpc_cni_prefix_delegation" {
  description = "노드당 파드 수 제한 완화 (접두사 위임)"
  type        = bool
  default     = true
}

variable "enable_ebs_csi" {
  type    = bool
  default = true
}

variable "pod_identities" {
  description = "이름 → { namespace, service_account, policy_json } (Pod Identity 역할)"
  type = map(object({
    namespace       = string
    service_account = string
    policy_json     = string
  }))
  default = {}
}

variable "admin_principal_arns" {
  description = "클러스터 관리자 IAM 주체 ARN 목록"
  type        = list(string)
  default     = []
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "cluster_log_types" {
  description = "컨트롤 플레인 로그 종류 (api, audit, authenticator, controllerManager, scheduler)"
  type        = list(string)
  default     = ["audit", "authenticator"]
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "secrets_kms" {
  description = "Kubernetes Secret 을 KMS 키로 암호화 (키당 월 1달러)"
  type        = bool
  default     = true
}