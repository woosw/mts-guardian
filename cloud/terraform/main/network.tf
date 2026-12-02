# VPC 10.20.0.0/16 — 영역 2개(a, c). VPC·서브넷·S3 게이트웨이 엔드포인트는 무료라 항상 만든다.
# NAT 는 시간당 과금 → EKS 나 Databricks 클래식 컴퓨트를 켤 때만 만든다.
locals {
  azs      = ["${var.region}a", "${var.region}c"]
  need_nat = var.enable_eks || var.enable_databricks_workspace
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${local.prefix}-vpc" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${local.prefix}-igw" }
}

# public: ALB·NAT (/24 × 2 = 10.20.200.0/24, 10.20.201.0/24)
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  availability_zone       = local.azs[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, 200 + count.index)
  map_public_ip_on_launch = false
  tags = {
    Name                     = "${local.prefix}-public-${substr(local.azs[count.index], -1, 1)}"
    "kubernetes.io/role/elb" = "1"
  }
}

# eks: 노드·파드 (VPC CNI 가 파드마다 IP 사용 → /19 × 2 = 10.20.64.0/19, 10.20.96.0/19)
resource "aws_subnet" "eks" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr, 3, 2 + count.index)
  tags = {
    Name                              = "${local.prefix}-eks-${substr(local.azs[count.index], -1, 1)}"
    "kubernetes.io/role/internal-elb" = "1"
  }
}

# dbx: Databricks 클래식 컴퓨트 (요구 넷마스크 /17~/26 → /22 × 2 = 10.20.32.0/22, 10.20.36.0/22)
resource "aws_subnet" "dbx" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr, 6, 8 + count.index)
  tags              = { Name = "${local.prefix}-dbx-${substr(local.azs[count.index], -1, 1)}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
  tags = { Name = "${local.prefix}-public" }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# NAT 1개 (비용 때문에 영역 a 에만. 운영이라면 영역마다 1개)
resource "aws_eip" "nat" {
  count  = local.need_nat ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${local.prefix}-nat" }
}

resource "aws_nat_gateway" "main" {
  count         = local.need_nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${local.prefix}-nat" }
  depends_on    = [aws_internet_gateway.main]
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${local.prefix}-private" }
}

resource "aws_route" "private_nat" {
  count                  = local.need_nat ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.main[0].id
}

resource "aws_route_table_association" "eks" {
  count          = 2
  subnet_id      = aws_subnet.eks[count.index].id
  route_table_id = aws_route_table.private.id
}

resource "aws_route_table_association" "dbx" {
  count          = 2
  subnet_id      = aws_subnet.dbx[count.index].id
  route_table_id = aws_route_table.private.id
}

# S3 게이트웨이 엔드포인트 (무료): 이미지 레이어·모델·데이터 트래픽이 NAT 를 거치지 않게
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  tags              = { Name = "${local.prefix}-s3" }
}
