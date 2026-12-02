# 허브: Transit Gateway + Egress VPC (중앙 NAT). 스포크는 기본 경로를 TGW 로 보내 이 NAT 로 나간다.
#   spoke 10.20/16 ─┐
#                   ├─ TGW ── Egress VPC(10.0/16) ── NAT ── IGW ── 인터넷
#   spoke 10.21/16 ─┘
# 운영 기준 확장(설계만): Network Firewall 검사 VPC, 공유 인터페이스 엔드포인트 + Route 53 Resolver,
#                       스포크끼리 격리하는 TGW 라우트 테이블 분리, 다중 계정(RAM 공유).
terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

variable "name" { type = string }
variable "cidr" { type = string }
variable "azs" { type = list(string) }

variable "spoke_cidrs" {
  description = "돌아오는 트래픽을 TGW 로 보낼 스포크 대역"
  type        = list(string)
}

resource "aws_ec2_transit_gateway" "this" {
  description                     = "${var.name} hub"
  default_route_table_association = "enable"
  default_route_table_propagation = "enable"
  dns_support                     = "enable"
  tags                            = { Name = "${var.name}-tgw" }
}

resource "aws_vpc" "egress" {
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.name}-egress-vpc" }
}

resource "aws_internet_gateway" "egress" {
  vpc_id = aws_vpc.egress.id
  tags   = { Name = "${var.name}-egress-igw" }
}

# public: NAT. x.x.0.0/24, x.x.1.0/24
resource "aws_subnet" "public" {
  count             = 2
  vpc_id            = aws_vpc.egress.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 8, count.index)
  tags              = { Name = "${var.name}-egress-public-${substr(var.azs[count.index], -1, 1)}" }
}

# tgw: 연결 전용 /28. x.x.255.0/28, x.x.255.16/28
resource "aws_subnet" "tgw" {
  count             = 2
  vpc_id            = aws_vpc.egress.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 12, 4080 + count.index)
  tags              = { Name = "${var.name}-egress-tgw-${substr(var.azs[count.index], -1, 1)}" }
}

resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${var.name}-egress-nat" }
}

# 비용 때문에 NAT 1개 (운영이라면 영역마다)
resource "aws_nat_gateway" "this" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${var.name}-egress-nat" }
  depends_on    = [aws_internet_gateway.egress]
}

resource "aws_ec2_transit_gateway_vpc_attachment" "egress" {
  transit_gateway_id = aws_ec2_transit_gateway.this.id
  vpc_id             = aws_vpc.egress.id
  subnet_ids         = aws_subnet.tgw[*].id
  tags               = { Name = "${var.name}-egress-attach" }
}

# TGW: 인터넷으로 가는 트래픽은 모두 Egress VPC 로
resource "aws_ec2_transit_gateway_route" "default" {
  transit_gateway_route_table_id = aws_ec2_transit_gateway.this.association_default_route_table_id
  destination_cidr_block         = "0.0.0.0/0"
  transit_gateway_attachment_id  = aws_ec2_transit_gateway_vpc_attachment.egress.id
}

# Egress VPC 안: TGW 서브넷 → NAT, public 서브넷 → IGW (+ 스포크로 돌아가는 경로는 TGW)
resource "aws_route_table" "tgw" {
  vpc_id = aws_vpc.egress.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.this.id
  }
  tags = { Name = "${var.name}-egress-tgw" }
}

resource "aws_route_table_association" "tgw" {
  count          = 2
  subnet_id      = aws_subnet.tgw[count.index].id
  route_table_id = aws_route_table.tgw.id
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.egress.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.egress.id
  }
  dynamic "route" {
    for_each = var.spoke_cidrs
    content {
      cidr_block         = route.value
      transit_gateway_id = aws_ec2_transit_gateway.this.id
    }
  }
  tags       = { Name = "${var.name}-egress-public" }
  depends_on = [aws_ec2_transit_gateway_vpc_attachment.egress]
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

output "tgw_id" { value = aws_ec2_transit_gateway.this.id }
output "egress_vpc_id" { value = aws_vpc.egress.id }
output "nat_public_ip" { value = aws_eip.nat.public_ip }
