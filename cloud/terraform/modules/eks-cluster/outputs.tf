output "cluster_name" {
  value = aws_eks_cluster.this.name
}

output "cluster_arn" {
  value = aws_eks_cluster.this.arn
}

output "endpoint" {
  value = aws_eks_cluster.this.endpoint
}

output "node_group_arns" {
  value = { for k, g in aws_eks_node_group.this : k => g.arn }
}

output "pod_role_arns" {
  value = { for k, r in aws_iam_role.pod : k => r.arn }
}
