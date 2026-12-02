output "vpc_id" {
  value = aws_vpc.main.id
}

output "subnets" {
  value = {
    public = aws_subnet.public[*].cidr_block
    eks    = aws_subnet.eks[*].cidr_block
    dbx    = aws_subnet.dbx[*].cidr_block
  }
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

output "promotion_hook_url" {
  value = var.enable_promotion_hook ? aws_lambda_function_url.promotion[0].function_url : null
}

output "github_actions_role_arn" {
  value = var.github_repo == "" ? null : aws_iam_role.gha[0].arn
}
