# dev 환경 공용 값 (커밋함). 모든 컴포넌트가 같은 파일을 쓴다:
#   terraform plan -var-file=../dev.tfvars -var-file=../secret.tfvars
# 개인정보·비밀은 secret.tfvars(커밋 안 함) 또는 CI 시크릿 TF_VAR_* 로만.
# 상태 버킷은 init 때 -backend-config 로 (계정 ID 를 코드에 두지 않음).

region      = "ap-southeast-2" # 샌드박스 프로젝트가 시드니만 허용
github_repo = "woosw/mts-guardian"
# 이 저장소는 변경 불가 sub 형식 (owner·repo 숫자 ID 포함)
github_oidc_sub_prefix = "repo:woosw@75053865/mts-guardian@1476228133"

# 10-foundation: 샌드박스 조직 SCP 가 access-analyzer·guardduty 의 TagResource 를 막음 (조직이 중앙 관리)
enable_access_analyzer = false
enable_guardduty       = false

# 20-network: EKS·Databricks 켜기 전에 출구를 연다
enable_nat = false # 시간당 약 0.06달러. EKS·고객 관리형 VPC Databricks 켤 때만 true
enable_hub = false

# 30-platform
# Databricks 고객 관리형 VPC 워크스페이스: 조직 정책이 외부 계정의 교차 계정 역할 사용을 막아
# 자격 증명 검증 실패 → 보류. ML 실험은 같은 계정의 서버리스 워크스페이스에서 (ml/claim_anomaly/databricks/)
enable_eks        = false
enable_databricks = false

# 40-ops
canary_percent = 0

# 50-databricks
enable_serving = false
