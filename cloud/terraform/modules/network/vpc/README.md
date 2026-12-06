# network/vpc

범용 VPC. 서브넷을 map 으로 받아 영역마다 하나씩 만든다 (`cidrsubnet(cidr, newbits, netnum + 영역 번호)`).

- 출구: `nat_mode = "single"` (자체 NAT 1개) 또는 `transit_gateway.default_route = true` (허브로)
- 허브로 쓸 때: `transit_gateway.public_routes` 에 스포크 대역 → public 라우팅 테이블이 TGW 로 돌려보냄
- S3 게이트웨이 엔드포인트 기본 생성 (무료)

```hcl
module "vpc" {
  source = "../../modules/network/vpc"
  name   = "app-dev"
  cidr   = "10.20.0.0/16"
  azs    = ["ap-southeast-2a", "ap-southeast-2c"]
  subnets = {
    public = { newbits = 8, netnum = 200, public = true, tags = { "kubernetes.io/role/elb" = "1" } }
    app    = { newbits = 3, netnum = 2 }   # 10.20.64.0/19, 10.20.96.0/19
    tgw    = { newbits = 12, netnum = 4080 } # 10.20.255.0/28, .16/28
  }
  nat_mode = "single"
}
```

출력: `vpc_id`, `subnet_ids["app"]` (영역 순서 목록), `subnet_cidrs`, `private_route_table_id`, `tgw_attachment_id`.
테스트: `terraform test` (`tests/`, 목 프로바이더라 계정 불필요).
