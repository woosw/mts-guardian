output "data_bucket" {
  value = aws_s3_bucket.data.bucket
}

output "ecr_repository_url" {
  value = aws_ecr_repository.api.repository_url
}

output "queue_urls" {
  value = { for k, q in aws_sqs_queue.q : k => q.url }
}

output "api_url" {
  value = var.enable_lambda ? aws_lambda_function_url.api[0].function_url : null
}

output "github_actions_role_arn" {
  value = var.github_repo == "" ? null : aws_iam_role.gha[0].arn
}
