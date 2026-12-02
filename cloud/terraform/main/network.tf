# 네트워크: 스포크 VPC 1개(10.20.0.0/16) + 선택적 허브(TGW + Egress VPC 10.0.0.0/16)
#   enable_hub = false : 스포크가 자체 NAT 사용 (EKS·Databricks 를 켤 때만 생성) — 기본, 저렴
#   enable_hub = true  : 스포크 기본 경로 → TGW → 허브 NAT (hub-spoke 시연, 시간당 약 0.2달러 추가)
locals {
  azs      = ["${var.region}a", "${var.region}c"]
  need_nat = var.enable_eks || var.enable_databricks_workspace
}

module "hub" {
  source      = "../modules/hub"
  count       = var.enable_hub ? 1 : 0
  name        = local.prefix
  cidr        = var.hub_cidr
  azs         = local.azs
  spoke_cidrs = [var.vpc_cidr]
}

module "spoke" {
  source     = "../modules/spoke-vpc"
  name       = local.prefix
  cidr       = var.vpc_cidr
  azs        = local.azs
  enable_nat = local.need_nat
  use_hub    = var.enable_hub
  tgw_id     = var.enable_hub ? module.hub[0].tgw_id : ""
}
