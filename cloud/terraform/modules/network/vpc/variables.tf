variable "name" {
  description = "리소스 이름 접두사 (예: mts-guardian-dev)"
  type        = string
}

variable "cidr" {
  description = "VPC 대역"
  type        = string
  validation {
    condition     = can(cidrhost(var.cidr, 0))
    error_message = "cidr 는 올바른 IPv4 CIDR 이어야 합니다."
  }
}

variable "azs" {
  description = "가용 영역 목록. 서브넷은 영역마다 하나씩 만든다."
  type        = list(string)
  validation {
    condition     = length(var.azs) >= 1
    error_message = "가용 영역이 하나 이상 필요합니다."
  }
}

variable "subnets" {
  description = <<-EOT
    서브넷 정의. 영역 i 의 대역 = cidrsubnet(cidr, newbits, netnum + i).
    예: { public = { newbits = 8, netnum = 200, public = true }, app = { newbits = 3, netnum = 2 } }
  EOT
  type = map(object({
    newbits = number
    netnum  = number
    public  = optional(bool, false)
    tags    = optional(map(string), {})
  }))
}

variable "nat_mode" {
  description = "none | single (첫 영역의 nat_subnet 에 NAT 1개)"
  type        = string
  default     = "none"
  validation {
    condition     = contains(["none", "single"], var.nat_mode)
    error_message = "nat_mode 는 none 또는 single 입니다."
  }
}

variable "nat_subnet" {
  description = "NAT 를 둘 public 서브넷 이름"
  type        = string
  default     = "public"
}

variable "transit_gateway" {
  description = <<-EOT
    Transit Gateway 연결. null 이면 연결 안 함.
      id            : TGW ID
      subnet        : 연결 전용 서브넷 이름 (/28 권장)
      default_route : private 서브넷 기본 경로를 TGW 로 (스포크)
      public_routes : public 라우팅 테이블에서 TGW 로 보낼 대역 (허브 → 스포크 복귀)
  EOT
  type = object({
    id            = string
    subnet        = string
    default_route = optional(bool, false)
    public_routes = optional(list(string), [])
  })
  default = null
}

variable "s3_gateway_endpoint" {
  type    = bool
  default = true
}

variable "flow_log_bucket_arn" {
  description = "VPC Flow Logs 를 보낼 S3 버킷 ARN. null 이면 끔"
  type        = string
  default     = null
}

variable "flow_log_traffic_type" {
  type    = string
  default = "REJECT" # 거부된 트래픽만: 보안 점검에 충분하고 저장량이 적다
  validation {
    condition     = contains(["ACCEPT", "REJECT", "ALL"], var.flow_log_traffic_type)
    error_message = "ACCEPT | REJECT | ALL"
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}
