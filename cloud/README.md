# MTS Guardian 클라우드판: AWS + Databricks + Terraform

목표: kind 클러스터 구성을 **AWS + Databricks**로 옮기고, 모든 클라우드 자원을 **Terraform**으로 만든다.
제약: 계정 없음 → 새로 만든다. 비용 **거의 0** (AWS 무료 플랜 크레딧, Databricks Free Edition 범위).

## 1. 대응표 (kind → 클라우드)

| 역할 | kind (지금) | 클라우드 | 비용 메모 |
|---|---|---|---|
| 학습 파이프라인 | KFP 2.18 | **Databricks Lakeflow Jobs** (서버리스) | Free Edition 포함 |
| 하이퍼파라미터 탐색 | Katib | Databricks Job 안에서 Optuna/작은 그리드 | 포함 |
| 데이터 배치·스케줄 | Airflow | Databricks Job 스케줄 (cron) | 포함 |
| 실험·모델 관리 | MLflow 3.18 (직접 설치) | **Databricks 관리형 MLflow + Unity Catalog 모델** (`workspace.mts_guardian.claim_anomaly`, alias `champion`/`challenger`) | 포함 |
| 모델 서빙 | KServe RawDeployment | **1안** Databricks Model Serving(0까지 축소) / **2안** AWS Lambda 컨테이너가 모델 파일을 읽어 점수 계산 | 1안은 Free Edition 허용 범위 확인 필요, 2안은 Lambda 무료 한도 안 |
| 데이터 저장 | PVC, Postgres | Databricks UC 볼륨·Delta 테이블 (학습), S3 (원본·산출물) | S3 5GB 무료 |
| 백엔드 API | FastAPI 파드 | **Lambda 컨테이너 + Function URL** | 월 100만 요청 무료 |
| 메시지 큐 | Kafka (Strimzi) | **SQS** (토픽마다 큐 + DLQ) | 월 100만 요청 무료. MSK는 시간당 과금이라 제외 |
| 소비자 워커 | Kafka 소비자 파드 | SQS 트리거 Lambda | 무료 한도 안 |
| DB | Postgres 17 | 기본: 끔(`enable_rds=false`). 켜면 RDS PostgreSQL `db.t4g.micro` | 크레딧 소모 → 시연 때만 |
| 이미지 저장소 | localhost:5001 | ECR (수명 정책: 최근 3개만) | 500MB 무료 |
| 비밀값 | Sealed Secrets | SSM Parameter Store `SecureString` (Standard) | 무료 (Secrets Manager는 유료라 제외) |
| 모니터링 | Prometheus·Grafana | CloudWatch Logs·Metrics·알람 (보존 7일) + Databricks 추론 테이블 | 무료 한도 안 |
| LLM 추적 | Langfuse | Databricks MLflow Tracing | 포함 |
| 프런트엔드 | Next.js 파드 | S3 정적 사이트 + CloudFront (선택, 기본 끔) | 무료 한도 안 |
| CI/CD | GHA + ArgoCD | GHA + **OIDC 역할**(장기 키 없음) → `terraform plan/apply`, ECR 푸시, Databricks 번들 배포 | 무료 |
| 비용 안전장치 | – | **AWS Budgets** 월 1달러 경보(80%·100%) | 예산 2개까지 무료 |

**쓰지 않는 것(비용 때문에):** EKS(시간당 과금), MSK, NAT 게이트웨이, Secrets Manager, 상시 켜진 RDS·서빙 엔드포인트.
→ 포트폴리오 글에서는 "kind/kubeadm에서 KFP·KServe·Kafka로 직접 운영한 버전"과 "관리형으로 옮긴 버전"을 나란히 비교한다.

## 2. Terraform 구조 (`cloud/terraform/`)

```
bootstrap/        # 상태 저장 S3 버킷 (처음 한 번, 로컬 상태로 apply)
main/             # 실제 자원. 백엔드 = bootstrap 버킷 (use_lockfile, DynamoDB 불필요)
  versions.tf providers.tf variables.tf outputs.tf
  budget.tf       # 월 예산 경보
  storage.tf      # S3 데이터 버킷, ECR, SQS(+DLQ), SSM 비밀값 자리
  compute.tf      # Lambda API·SQS 워커, IAM 최소 권한, 로그 7일, (선택) RDS
  github_oidc.tf  # GHA OIDC 역할 (plan + 이미지 배포)
  databricks.tf   # UC 스키마·볼륨, 학습 Job, (선택) 서빙 엔드포인트
  terraform.tfvars.example
```
- 비용이 드는 자원은 전부 `enable_*` 변수로 기본 꺼 둠: `enable_rds`, `enable_model_serving`, `enable_lambda`(이미지 푸시 전엔 만들 수 없음).
- Databricks Free Edition은 **계정 API가 없어서 워크스페이스 자체는 Terraform으로 못 만든다.** 워크스페이스는 웹에서 가입해 만들고, 그 안의 자원(스키마·볼륨·Job·서빙)만 Terraform으로 만든다 (워크스페이스 URL + 개인 토큰).

## 3. 진행 순서

| 단계 | 누가 | 내용 |
|---|---|---|
| 0 | **사용자** | AWS 계정 생성(무료 플랜 선택, 루트 MFA), IAM Identity Center 사용자 1명(관리자). Databricks Free Edition 가입 → 개인 토큰 발급. 결제 수단 입력·비밀번호·MFA는 직접 |
| 1 | Claude | `bootstrap` apply → 상태 버킷. `main` apply (예산·S3·ECR·SQS·IAM·SSM·OIDC, Databricks 스키마) |
| 2 | Claude | 학습 코드를 Databricks Job으로 이식 (`ml/claim_anomaly`는 MLflow·sklearn만 써서 거의 그대로; 레지스트리를 `databricks-uc`로) |
| 3 | Claude | 서빙: Free Edition 서빙 가능 여부 확인 → 1안 또는 2안 |
| 4 | Claude | 백엔드를 Lambda 이미지로(Mangum 등 어댑터는 새 라이브러리라 사용자 확인 후), Kafka 생산·소비를 SQS로 바꾸는 어댑터 |
| 5 | Claude | GHA: OIDC로 plan(PR)·apply(main), ECR 푸시, Databricks 배포 |
| 6 | 함께 | 시연 후 `terraform destroy` 또는 `enable_*` 끄기로 비용 0 유지 |

## 4. 확인이 필요한 것 (추측으로 정하지 않음)
- Databricks Free Edition에서 Model Serving 엔드포인트·Terraform 프로바이더(PAT 인증)를 어디까지 쓸 수 있는지 — 가입 후 실제로 확인.
- AWS 무료 플랜(2025-07 이후 가입 계정)의 크레딧 액수·기간과 RDS 허용 범위 — 가입 화면 기준으로 확인.
- 백엔드 Lambda 어댑터·SQS 클라이언트(boto3) 추가는 새 라이브러리라 추가 전에 사용자 확인.
