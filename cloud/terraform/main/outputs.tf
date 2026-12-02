output "vpc_id" {
  value = module.spoke.vpc_id
}

output "subnets" {
  value = module.spoke.subnet_cidrs
}

output "hub" {
  value = var.enable_hub ? {
    tgw_id        = module.hub[0].tgw_id
    egress_vpc_id = module.hub[0].egress_vpc_id
    nat_public_ip = module.hub[0].nat_public_ip
  } : null
}

output "data_bucket" {
  value = aws_s3_bucket.data.bucket
}

output "ecr_repository_urls" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "eks_cluster_name" {
  value = var.enable_eks ? aws_eks_cluster.main[0].name : null
}

output "kubeconfig_command" {
  value = var.enable_eks ? "aws eks update-kubeconfig --region ${var.region} --name ${aws_eks_cluster.main[0].name}" : null
}

output "databricks_workspace_url" {
  value = var.enable_databricks_workspace ? databricks_mws_workspaces.this[0].workspace_url : null
}

# workspace 스택 입력값 (storage credential·external location·catalog)
output "uc_storage" {
  value = var.enable_databricks_workspace ? {
    role_arn    = aws_iam_role.uc[0].arn
    uc_bucket   = aws_s3_bucket.uc[0].bucket
    data_bucket = aws_s3_bucket.data.bucket
    root_bucket = aws_s3_bucket.dbx_root[0].bucket
  } : null
}

output "promotion_hook_url" {
  value = var.enable_promotion_hook ? aws_lambda_function_url.promotion[0].function_url : null
}

output "github_actions_role_arn" {
  value = var.github_repo == "" ? null : aws_iam_role.gha[0].arn
}
