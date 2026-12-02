provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "mts-guardian", managed_by = "terraform", env = var.env }
  }
}

# Free Edition: 워크스페이스는 웹 가입으로 만들고, 그 안의 자원만 관리한다.
# 인증은 환경 변수 DATABRICKS_HOST / DATABRICKS_TOKEN (코드·tfvars에 토큰을 넣지 않는다).
provider "databricks" {}
