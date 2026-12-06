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

variable "az_suffixes" {
  type    = list(string)
  default = ["a", "c"]
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16" # kind(10.96)·Docker(172.17~) 와 겹치지 않게
}

variable "subnets" {
  description = "network/vpc 모듈 subnets 입력 (영역 i 대역 = cidrsubnet(vpc_cidr, newbits, netnum + i))"
  type = map(object({
    newbits = number
    netnum  = number
    public  = optional(bool, false)
    tags    = optional(map(string), {})
  }))
  default = {
    public = { newbits = 8, netnum = 200, public = true, tags = { "kubernetes.io/role/elb" = "1" } } # 10.20.200.0/24, .201
    eks    = { newbits = 3, netnum = 2, tags = { "kubernetes.io/role/internal-elb" = "1" } }         # 10.20.64.0/19, .96
    dbx    = { newbits = 6, netnum = 8 }                                                             # 10.20.32.0/22, .36 (Databricks /17~/26)
    tgw    = { newbits = 12, netnum = 4080 }                                                         # 10.20.255.0/28, .16
  }
}

variable "enable_nat" {
  description = "스포크 자체 NAT (시간당 약 0.06달러). EKS·Databricks 를 켤 때 true"
  type        = bool
  default     = false
}

variable "enable_hub" {
  description = "hub-spoke: TGW + Egress VPC (시간당 약 0.2달러). 켜면 자체 NAT 는 만들지 않음"
  type        = bool
  default     = false
}

variable "hub_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "state_bucket" {
  type = string
}

variable "enable_flow_logs" {
  description = "거부 트래픽 VPC Flow Logs → 10-foundation 감사 버킷"
  type        = bool
  default     = true
}
