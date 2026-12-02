output "vpc_id" { value = module.spoke.vpc_id }
output "vpc_cidr" { value = module.spoke.cidr }
output "subnet_ids" { value = module.spoke.subnet_ids }
output "subnet_cidrs" { value = module.spoke.subnet_cidrs }

output "egress" {
  description = "출구 방식: hub | nat | none"
  value       = var.enable_hub ? "hub" : (var.enable_nat ? "nat" : "none")
}

output "hub" {
  value = var.enable_hub ? {
    tgw_id        = module.hub[0].tgw_id
    egress_vpc_id = module.hub[0].egress_vpc_id
    nat_public_ip = module.hub[0].nat_public_ip
  } : null
}
