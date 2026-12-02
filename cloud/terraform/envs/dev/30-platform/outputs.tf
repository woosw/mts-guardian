output "eks_cluster_name" {
  value = var.enable_eks ? module.eks[0].cluster_name : null
}

output "kubeconfig_command" {
  value = var.enable_eks ? "aws eks update-kubeconfig --region ${var.region} --name ${module.eks[0].cluster_name}" : null
}

output "databricks_workspace_url" {
  value = var.enable_databricks ? module.databricks_workspace[0].workspace_url : null
}

output "uc_storage" {
  description = "50-databricks 입력 (storage credential·external location·catalog)"
  value = var.enable_databricks ? {
    role_arn    = module.uc_storage[0].role_arn
    uc_bucket   = module.uc_storage[0].bucket
    data_bucket = local.foundation.data_bucket.name
    root_bucket = module.databricks_workspace[0].root_bucket
  } : null
}
