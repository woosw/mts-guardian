provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "mts-guardian", Env = var.env, ManagedBy = "terraform", Owner = var.owner }
  }
}

# Databricks 계정 수준(워크스페이스 생성). 인증은 계정 서비스 주체 OAuth:
#   export DATABRICKS_CLIENT_ID=... DATABRICKS_CLIENT_SECRET=...   (코드·tfvars 에 넣지 않는다)
provider "databricks" {
  alias      = "mws"
  host       = "https://accounts.cloud.databricks.com"
  account_id = var.databricks_account_id
}
