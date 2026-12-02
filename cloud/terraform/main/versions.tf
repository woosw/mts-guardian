terraform {
  required_version = ">= 1.10"
  required_providers {
    aws        = { source = "hashicorp/aws", version = "~> 6.0" }
    databricks = { source = "databricks/databricks", version = ">= 1.70" }
    archive    = { source = "hashicorp/archive", version = "~> 2.7" } # Lambda 코드 zip
  }
  # 버킷 이름은 bootstrap 출력값. init 때 넘긴다:
  #   terraform init -backend-config="bucket=mts-guardian-tfstate-<계정ID>"
  backend "s3" {
    key          = "main/terraform.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true # S3 자체 잠금 (DynamoDB 테이블 불필요)
  }
}
