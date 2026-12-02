# 스포크 VPC: public(ALB) · eks(/19) · dbx(/22) · tgw(/28) 서브넷, 영역 2개.
# 출구는 둘 중 하나:
#   - 단독 모드 (tgw_id = "")  : 자체 NAT 1개 (enable_nat 일 때만)
#   - 허브 모드 (tgw_id 지정)  : 기본 경로를 Transit Gateway 로 → 허브 Egress VPC 의 NAT 공유
terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

variable "name" { type = string }
variable "cidr" { type = string }
variable "azs" { type = list(string) }

variable "enable_nat" {
  description = "단독 모드에서 NAT 생성 (허브 모드면 무시)"
  type        = bool
  default     = false
}

variable "use_hub" {
  description = "허브(TGW)에 연결. tgw_id 가 apply 때 정해져도 count 를 계산할 수 있게 별도 bool"
  type        = bool
  default     = false
}

variable "tgw_id" {
  type    = string
  default = ""
}

locals {
  hub = var.use_hub
  nat = var.enable_nat && !var.use_hub
}

resource "aws_vpc" "this" {
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.name}-vpc" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-igw" }
}

# public: ALB (·단독 모드 NAT). x.x.200.0/24, x.x.201.0/24
resource "aws_subnet" "public" {
  count             = 2
  vpc_id            = aws_vpc.this.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 8, 200 + count.index)
  tags = {
    Name                     = "${var.name}-public-${substr(var.azs[count.index], -1, 1)}"
    "kubernetes.io/role/elb" = "1"
  }
}

# eks: 노드·파드 (VPC CNI). x.x.64.0/19, x.x.96.0/19
resource "aws_subnet" "eks" {
  count             = 2
  vpc_id            = aws_vpc.this.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 3, 2 + count.index)
  tags = {
    Name                              = "${var.name}-eks-${substr(var.azs[count.index], -1, 1)}"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

# dbx: Databricks 클래식 컴퓨트 (/17~/26 요구). x.x.32.0/22, x.x.36.0/22
resource "aws_subnet" "dbx" {
  count             = 2
  vpc_id            = aws_vpc.this.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 6, 8 + count.index)
  tags              = { Name = "${var.name}-dbx-${substr(var.azs[count.index], -1, 1)}" }
}

# tgw: Transit Gateway 연결 전용 (AWS 권장 /28). x.x.255.0/28, x.x.255.16/28
resource "aws_subnet" "tgw" {
  count             = 2
  vpc_id            = aws_vpc.this.id
  availability_zone = var.azs[count.index]
  cidr_block        = cidrsubnet(var.cidr, 12, 4080 + count.index)
  tags              = { Name = "${var.name}-tgw-${substr(var.azs[count.index], -1, 1)}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
  tags = { Name = "${var.name}-public" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_eip" "nat" {
  count  = local.nat ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.name}-nat" }
}

resource "aws_nat_gateway" "this" {
  count         = local.nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${var.name}-nat" }
  depends_on    = [aws_internet_gateway.this]
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-private" }
}

resource "aws_route" "private_nat" {
  count                  = local.nat ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.this[0].id
}

resource "aws_ec2_transit_gateway_vpc_attachment" "this" {
  count              = local.hub ? 1 : 0
  transit_gateway_id = var.tgw_id
  vpc_id             = aws_vpc.this.id
  subnet_ids         = aws_subnet.tgw[*].id
  tags               = { Name = "${var.name}-tgw-attach" }
}

resource "aws_route" "private_tgw" {
  count                  = local.hub ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  transit_gateway_id     = var.tgw_id
  depends_on             = [aws_ec2_transit_gateway_vpc_attachment.this]
}

resource "aws_route_table_association" "private" {
  for_each = {
    eks-0 = aws_subnet.eks[0].id, eks-1 = aws_subnet.eks[1].id
    dbx-0 = aws_subnet.dbx[0].id, dbx-1 = aws_subnet.dbx[1].id
    tgw-0 = aws_subnet.tgw[0].id, tgw-1 = aws_subnet.tgw[1].id
  }
  subnet_id      = each.value
  route_table_id = aws_route_table.private.id
}

# S3 게이트웨이 엔드포인트 (무료): S3 트래픽은 NAT·TGW 를 거치지 않는다
data "aws_region" "this" {}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${data.aws_region.this.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  tags              = { Name = "${var.name}-s3" }
}

output "vpc_id" { value = aws_vpc.this.id }
output "cidr" { value = aws_vpc.this.cidr_block }
output "public_subnet_ids" { value = aws_subnet.public[*].id }
output "eks_subnet_ids" { value = aws_subnet.eks[*].id }
output "dbx_subnet_ids" { value = aws_subnet.dbx[*].id }

output "subnet_cidrs" {
  value = {
    public = aws_subnet.public[*].cidr_block
    eks    = aws_subnet.eks[*].cidr_block
    dbx    = aws_subnet.dbx[*].cidr_block
    tgw    = aws_subnet.tgw[*].cidr_block
  }
}

# 출구 경로가 준비됐다는 신호 (노드 그룹·워크스페이스가 depends_on 으로 기다림)
output "egress_ready" {
  value = concat(aws_route.private_nat[*].id, aws_route.private_tgw[*].id)
}
