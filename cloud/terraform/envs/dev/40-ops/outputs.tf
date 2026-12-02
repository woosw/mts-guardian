output "promotion_hook_url" {
  value = var.enable_promotion_hook ? module.promotion_hook[0].function_url : null
}

output "claims_ingest_queue_url" {
  value = var.enable_claims_ingest ? aws_sqs_queue.ingest[0].url : null
}

output "lambda_names" {
  value = compact([
    try(module.cost_guard[0].name, ""),
    try(module.promotion_hook[0].name, ""),
    try(module.claims_ingest[0].name, ""),
  ])
}
