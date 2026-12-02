# 계정 없이 도는 단위 테스트 (목 프로바이더). 실행: terraform init && terraform test
mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { region = "ap-northeast-2" }
  }
}

variables {
  name = "t"
  cidr = "10.20.0.0/16"
  azs  = ["ap-northeast-2a", "ap-northeast-2c"]
  subnets = {
    public = { newbits = 8, netnum = 200, public = true }
    eks    = { newbits = 3, netnum = 2 }
    dbx    = { newbits = 6, netnum = 8 }
    tgw    = { newbits = 12, netnum = 4080 }
  }
}

run "subnet_layout" {
  command = plan

  assert {
    condition     = aws_subnet.this["public-0"].cidr_block == "10.20.200.0/24" && aws_subnet.this["public-1"].cidr_block == "10.20.201.0/24"
    error_message = "public 서브넷 대역이 다릅니다."
  }
  assert {
    condition     = aws_subnet.this["eks-0"].cidr_block == "10.20.64.0/19" && aws_subnet.this["eks-1"].cidr_block == "10.20.96.0/19"
    error_message = "eks 서브넷 대역이 다릅니다."
  }
  assert {
    condition     = aws_subnet.this["dbx-0"].cidr_block == "10.20.32.0/22" && aws_subnet.this["dbx-1"].cidr_block == "10.20.36.0/22"
    error_message = "dbx 서브넷 대역이 다릅니다."
  }
  assert {
    condition     = aws_subnet.this["tgw-0"].cidr_block == "10.20.255.0/28" && aws_subnet.this["tgw-1"].cidr_block == "10.20.255.16/28"
    error_message = "tgw 서브넷 대역이 다릅니다."
  }
  assert {
    condition     = length(aws_route_table_association.public) == 2 && length(aws_route_table_association.private) == 6
    error_message = "public 2개, private 6개가 각자 라우팅 테이블에 연결돼야 합니다."
  }
  assert {
    condition     = length(aws_nat_gateway.this) == 0 && length(aws_ec2_transit_gateway_vpc_attachment.this) == 0
    error_message = "기본값은 NAT·TGW 없음."
  }
  assert {
    condition     = aws_vpc_endpoint.s3[0].service_name == "com.amazonaws.ap-northeast-2.s3"
    error_message = "S3 게이트웨이 엔드포인트 서비스 이름이 다릅니다."
  }
}

run "single_nat" {
  command = plan
  variables {
    nat_mode = "single"
  }
  assert {
    condition     = length(aws_nat_gateway.this) == 1 && length(aws_route.private_nat) == 1
    error_message = "NAT 1개와 private 기본 경로가 있어야 합니다."
  }
}

run "spoke_via_tgw" {
  command = plan
  variables {
    transit_gateway = { id = "tgw-0123456789abcdef0", subnet = "tgw", default_route = true }
  }
  assert {
    condition     = length(aws_ec2_transit_gateway_vpc_attachment.this) == 1 && length(aws_route.private_tgw_default) == 1
    error_message = "TGW 연결과 기본 경로가 있어야 합니다."
  }
  assert {
    condition     = length(aws_nat_gateway.this) == 0
    error_message = "허브 모드에서는 자체 NAT 가 없어야 합니다."
  }
}

run "reject_nat_and_tgw_default" {
  command = plan
  variables {
    nat_mode        = "single"
    transit_gateway = { id = "tgw-0123456789abcdef0", subnet = "tgw", default_route = true }
  }
  expect_failures = [terraform_data.checks]
}

run "reject_bad_cidr" {
  command = plan
  variables {
    cidr = "10.20.0.0"
  }
  expect_failures = [var.cidr]
}
