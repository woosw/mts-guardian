output "account_id" { value = local.account_id }
output "prefix" { value = local.prefix }

output "data_bucket" {
  value = { name = module.data_bucket.bucket, arn = module.data_bucket.arn }
}

output "ecr_repository_urls" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "ssm_parameters" {
  description = "이름 → { name, arn }"
  value       = { for k, p in aws_ssm_parameter.secrets : k => { name = p.name, arn = p.arn } }
}

output "ssm_path_arn" {
  value = "arn:aws:ssm:${var.region}:${local.account_id}:parameter/${var.project}/${var.env}/*"
}

output "budget_topic_arn" { value = module.budget.sns_topic_arn }
output "alerts_topic_arn" { value = aws_sns_topic.alerts.arn }

output "github_actions_role_arn" {
  value = var.github_repo == "" ? null : aws_iam_role.gha[0].arn
}
