terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 6.0" }
  }
}

data "aws_region" "this" {}

locals {
  # 서브넷 × 영역 펼치기: "<이름>-<영역 번호>" → 정의
  subnets = {
    for s in flatten([
      for name, cfg in var.subnets : [
        for i, az in var.azs : {
          key    = "${name}-${i}"
          name   = name
          index  = i
          az     = az
          cidr   = cidrsubnet(var.cidr, cfg.newbits, cfg.netnum + i)
          public = cfg.public
          tags   = cfg.tags
        }
      ]
    ]) : s.key => s
  }
  public_keys  = [for k, s in local.subnets : k if s.public]
  private_keys = [for k, s in local.subnets : k if !s.public]
  has_public   = length(local.public_keys) > 0
  nat          = var.nat_mode == "single"
  tgw          = var.transit_gateway != null
  tgw_default  = local.tgw ? var.transit_gateway.default_route : false
}

resource "aws_vpc" "this" {
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = merge(var.tags, { Name = "${var.name}-vpc" })
}

resource "aws_flow_log" "this" {
  count                    = var.flow_log_bucket_arn == null ? 0 : 1
  vpc_id                   = aws_vpc.this.id
  log_destination_type     = "s3"
  log_destination          = var.flow_log_bucket_arn
  traffic_type             = var.flow_log_traffic_type
  max_aggregation_interval = 600
  destination_options {
    file_format        = "parquet"
    per_hour_partition = true
  }
  tags = merge(var.tags, { Name = "${var.name}-flow" })
}

resource "aws_subnet" "this" {
  for_each          = local.subnets
  vpc_id            = aws_vpc.this.id
  availability_zone = each.value.az
  cidr_block        = each.value.cidr
  tags = merge(var.tags, each.value.tags, {
    Name = "${var.name}-${each.value.name}-${substr(each.value.az, -1, 1)}"
  })
}

# ---- public ----
resource "aws_internet_gateway" "this" {
  count  = local.has_public ? 1 : 0
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-igw" })
}

resource "aws_route_table" "public" {
  count  = local.has_public ? 1 : 0
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-public" })
}

resource "aws_route" "public_igw" {
  count                  = local.has_public ? 1 : 0
  route_table_id         = aws_route_table.public[0].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this[0].id
}

resource "aws_route_table_association" "public" {
  for_each       = toset(local.public_keys)
  subnet_id      = aws_subnet.this[each.key].id
  route_table_id = aws_route_table.public[0].id
}

# ---- NAT (단일) ----
resource "aws_eip" "nat" {
  count  = local.nat ? 1 : 0
  domain = "vpc"
  tags   = merge(var.tags, { Name = "${var.name}-nat" })
}

resource "aws_nat_gateway" "this" {
  count         = local.nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.this["${var.nat_subnet}-0"].id
  tags          = merge(var.tags, { Name = "${var.name}-nat" })
  depends_on    = [aws_internet_gateway.this]
}

# ---- private ----
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
  tags   = merge(var.tags, { Name = "${var.name}-private" })
}

resource "aws_route" "private_nat" {
  count                  = local.nat ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.this[0].id
}

resource "aws_route_table_association" "private" {
  for_each       = toset(local.private_keys)
  subnet_id      = aws_subnet.this[each.key].id
  route_table_id = aws_route_table.private.id
}

# ---- Transit Gateway ----
resource "aws_ec2_transit_gateway_vpc_attachment" "this" {
  count              = local.tgw ? 1 : 0
  transit_gateway_id = var.transit_gateway.id
  vpc_id             = aws_vpc.this.id
  subnet_ids         = [for i, _ in var.azs : aws_subnet.this["${var.transit_gateway.subnet}-${i}"].id]
  tags               = merge(var.tags, { Name = "${var.name}-tgw-attach" })
}

resource "aws_route" "private_tgw_default" {
  count                  = local.tgw_default ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  transit_gateway_id     = var.transit_gateway.id
  depends_on             = [aws_ec2_transit_gateway_vpc_attachment.this]
}

resource "aws_route" "public_tgw" {
  for_each               = local.tgw && local.has_public ? toset(var.transit_gateway.public_routes) : toset([])
  route_table_id         = aws_route_table.public[0].id
  destination_cidr_block = each.value
  transit_gateway_id     = var.transit_gateway.id
  depends_on             = [aws_ec2_transit_gateway_vpc_attachment.this]
}

# ---- S3 게이트웨이 엔드포인트 (무료) ----
resource "aws_vpc_endpoint" "s3" {
  count             = var.s3_gateway_endpoint ? 1 : 0
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${data.aws_region.this.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  tags              = merge(var.tags, { Name = "${var.name}-s3" })
}
