# 허브: Transit Gateway + Egress VPC(중앙 NAT). 스포크는 network/vpc 모듈에
#   transit_gateway = { id = <tgw_id>, subnet = "tgw", default_route = true } 로 붙는다.
# 운영 확장(설계만): Network Firewall 검사 VPC, 공유 인터페이스 엔드포인트, 스포크 격리 라우팅 테이블, RAM 공유.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.0" }
  }
}

variable "name" { type = string }

variable "cidr" {
  type = string
  validation {
    condition     = can(cidrhost(var.cidr, 0))
    error_message = "cidr 는 올바른 IPv4 CIDR 이어야 합니다."
  }
}

variable "azs" { type = list(string) }

variable "spoke_cidrs" {
  description = "허브로 돌아오는 트래픽을 TGW 로 보낼 스포크 대역"
  type        = list(string)
}

variable "tags" {
  type    = map(string)
  default = {}
}

resource "aws_ec2_transit_gateway" "this" {
  description                     = "${var.name} hub"
  default_route_table_association = "enable"
  default_route_table_propagation = "enable"
  dns_support                     = "enable"
  tags                            = merge(var.tags, { Name = "${var.name}-tgw" })
}

module "egress" {
  source = "../vpc"
  name   = "${var.name}-egress"
  cidr   = var.cidr
  azs    = var.azs
  subnets = {
    public = { newbits = 8, netnum = 0, public = true }
    tgw    = { newbits = 12, netnum = 4080 }
  }
  nat_mode = "single"
  transit_gateway = {
    id            = aws_ec2_transit_gateway.this.id
    subnet        = "tgw"
    public_routes = var.spoke_cidrs
  }
  s3_gateway_endpoint = false
  tags                = var.tags
}

# TGW: 인터넷으로 가는 트래픽은 모두 Egress VPC 로
resource "aws_ec2_transit_gateway_route" "default" {
  transit_gateway_route_table_id = aws_ec2_transit_gateway.this.association_default_route_table_id
  destination_cidr_block         = "0.0.0.0/0"
  transit_gateway_attachment_id  = module.egress.tgw_attachment_id
}

output "tgw_id" { value = aws_ec2_transit_gateway.this.id }
output "egress_vpc_id" { value = module.egress.vpc_id }
output "nat_public_ip" { value = module.egress.nat_public_ip }
