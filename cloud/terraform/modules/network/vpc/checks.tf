# 입력 조합 검사 (plan 단계에서 실패)
resource "terraform_data" "checks" {
  lifecycle {
    precondition {
      condition     = !(var.nat_mode == "single" && try(var.transit_gateway.default_route, false))
      error_message = "NAT 와 TGW 기본 경로를 동시에 쓸 수 없습니다 (출구는 하나)."
    }
    precondition {
      condition     = var.nat_mode == "none" || try(var.subnets[var.nat_subnet].public, false)
      error_message = "nat_subnet 은 public = true 인 서브넷이어야 합니다."
    }
    precondition {
      condition     = var.transit_gateway == null || contains(keys(var.subnets), try(var.transit_gateway.subnet, ""))
      error_message = "transit_gateway.subnet 이 subnets 에 없습니다."
    }
  }
}
