output "job_id" { value = databricks_job.train.id }
output "model_name" { value = local.model }
output "catalog" { value = databricks_catalog.this.name }
