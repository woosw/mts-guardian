output "vpc_id" {
  value = aws_vpc.this.id
}

output "cidr" {
  value = aws_vpc.this.cidr_block
}

output "subnet_ids" {
  description = "서브넷 이름 → 영역 순서대로 ID 목록"
  value       = { for name, _ in var.subnets : name => [for i, _ in var.azs : aws_subnet.this["${name}-${i}"].id] }
}

output "subnet_cidrs" {
  value = { for name, _ in var.subnets : name => [for i, _ in var.azs : aws_subnet.this["${name}-${i}"].cidr_block] }
}

output "private_route_table_id" {
  value = aws_route_table.private.id
}

output "public_route_table_id" {
  value = try(aws_route_table.public[0].id, null)
}

output "tgw_attachment_id" {
  value = try(aws_ec2_transit_gateway_vpc_attachment.this[0].id, null)
}

output "nat_public_ip" {
  value = try(aws_eip.nat[0].public_ip, null)
}
