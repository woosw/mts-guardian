# MTS Guardian 클라우드판: Databricks on AWS + EKS + Lambda (Terraform)

kind 클러스터 구성을 AWS 로 옮긴다. 모든 클라우드 자원은 Terraform 으로 만든다.
예산: 월 2~3만 원. 상시 켜 두는 것은 거의 0, **EKS·NAT·Databricks 클러스터는 시연 때만** 켠다.

## 1. 역할 분담

| 영역 | 담당 | kind 에서 대체되는 것 |
|---|---|---|
| 학습 파이프라인 | **Databricks Jobs** (분할 → 학습·선택 → 평가·등록) | KFP |
| 하이퍼파라미터 탐색 | Job 안 Optuna | Katib |
| 실험·레지스트리 | Databricks MLflow + **Unity Catalog** (`champion`/`challenger`) | MLflow 서버 |
| 재학습 스케줄 | Job 스케줄 | Airflow |
| **추론 서빙** | **Databricks Model Serving** (0까지 축소, 추론 테이블) | KServe |
| 백엔드·프런트엔드 | **EKS** (ALB 1개: `/` 프런트, `/api` 백엔드) | kind 파드 |
| Kafka·모니터링 | EKS 위 Strimzi·kube-prometheus-stack (기존 Helm) | 그대로 |
| 운영 자동화 | **Lambda 3종** (아래) | `ops.kserve_rollout` 등 |
| 비밀값 | SSM Parameter Store → Pod Identity | Sealed Secrets |
| 이미지 | ECR `mts-guardian/{backend,frontend}` | localhost:5001 |
| CI/CD | GitHub Actions OIDC | 그대로 |

### Lambda 3종 (VPC 밖, Python 3.12, 표준 라이브러리 + boto3만)
| 함수 | 트리거 | 하는 일 |
|---|---|---|
| `cost-guard` | EventBridge 매일 23:00 KST · 예산 100% 예측 SNS | EKS 노드 그룹 0대, Databricks 클러스터 종료 |
| `promotion-hook` | 학습 Job 성공 웹훅 → **Function URL** (Basic 인증, 비밀은 SSM) | UC `champion` 버전을 서빙 엔드포인트에 반영 (`canary_percent` 로 카나리) |
| `claims-ingest` | S3 `inbox/*.jsonl` → **SQS**(+DLQ, 5회) | 청구 행 검증 → `validated/` · `quarantine/`, DLQ 쌓이면 메일 |

## 2. 네트워크 (`10.20.0.0/16`, 영역 a·c)

| 서브넷 | a | c | 용도 |
|---|---|---|---|
| public | 10.20.200.0/24 | 10.20.201.0/24 | ALB, NAT |
| eks | 10.20.64.0/19 | 10.20.96.0/19 | 노드·파드 (VPC CNI, 접두사 위임) |
| dbx | 10.20.32.0/22 | 10.20.36.0/22 | Databricks 클래식 컴퓨트 (요구 /17~/26) |

| tgw | 10.20.255.0/28 | 10.20.255.16/28 | Transit Gateway 연결 전용 |

- 모듈: `modules/spoke-vpc`(위 서브넷), `modules/hub`(TGW + Egress VPC `10.0.0.0/16`).
- **단독 모드** (`enable_hub=false`, 기본): 스포크 자체 NAT 1개. `enable_eks`·`enable_databricks_workspace` 가 켜질 때만 생긴다.
- **hub-spoke 모드** (`enable_hub=true`): 스포크 NAT 없음, 기본 경로 → TGW → 허브 Egress VPC NAT. 스포크를 늘릴 땐 `module "spoke"` 를 하나 더(예: prod `10.21.0.0/16`) 붙이고 `spoke_cidrs` 에 추가.
  비용: TGW 연결 2개(시간당 약 0.07달러씩) + NAT → 시간당 약 0.2달러. 시연 때만.
- 운영 기준 확장(설계만): Network Firewall 검사 VPC, 공유 인터페이스 엔드포인트 + Route 53 Resolver, 스포크 격리용 TGW 라우트 테이블, 다중 계정(Organizations·RAM).
- S3 게이트웨이 엔드포인트(무료)로 이미지 레이어·데이터가 NAT·TGW 를 거치지 않는다.

### Databricks 가 쓰는 S3
| 버킷 | 용도 | 연결 |
|---|---|---|
| `…-dbx-root-<계정>` | 워크스페이스 루트 (시스템 파일·Job 로그) | `databricks_mws_storage_configurations` |
| `…-uc-<계정>` | 카탈로그 `mts` 관리 저장소: 테이블·볼륨·**모델 파일**·추론 테이블 | IAM 역할 `…-uc-access` → storage credential → external location → `databricks_catalog.storage_root` |
| `…-data-<계정>` `validated/` | claims-ingest 가 검증한 청구 (읽기 전용) | 같은 역할, external location `read_only` |

다이어그램: [docs/network.drawio](docs/network.drawio) (AWS 아이콘, hub-spoke·단독 2페이지)

## 3. 이름 규칙
`{프로젝트}-{환경}-{구성요소}` = `mts-guardian-demo-eks`, `mts-guardian-demo-cost-guard` …
버킷은 계정 ID 접미사, SSM 은 `/mts-guardian/demo/<이름>`, UC 는 밑줄(`mts_guardian.claim_anomaly`).
공통 태그 `Project`·`Env`·`ManagedBy`·`Owner` (provider `default_tags`).

## 4. Terraform 구조

```
cloud/
  lambda/{cost_guard,promotion_hook,claims_ingest}/handler.py
  terraform/
    bootstrap/   상태 버킷 (처음 한 번, 로컬 상태)
    main/        AWS 자원 + Databricks 워크스페이스(계정 API)
      network.tf eks.tf storage.tf databricks_workspace.tf lambda_ops.tf budget.tf github_oidc.tf
    workspace/   워크스페이스 안: UC 스키마·볼륨, 학습 Job, 서빙, 웹훅 목적지
    validate.sh  계정 없이 fmt·validate + Lambda 문법 검사 (컨테이너)
```

토글 (기본값):
| 변수 | 기본 | 켜면 |
|---|---|---|
| `enable_eks` | false | EKS + 노드 2대(스팟 t3.medium) + NAT |
| `enable_databricks_workspace` | false | 교차 계정 역할·루트 버킷·네트워크·워크스페이스 + NAT |
| `enable_cost_guard` / `enable_promotion_hook` / `enable_claims_ingest` | true | Lambda 3종 (무료 한도) |
| (workspace) `enable_serving` | false | 모델 v1 등록 후 엔드포인트 생성 |

## 5. 비용 (서울, 대략)
| 상태 | 비용 |
|---|---|
| 평소 (VPC·S3·ECR·SSM·Lambda·예산) | 월 1달러 미만 |
| 12시간 시연 (EKS 2노드 스팟 + NAT + Databricks 클러스터 자동 종료 + 서빙) | 약 7~10달러 |
| 잊고 켜 둔 경우 | cost-guard 가 매일 밤 노드 0대·클러스터 종료 (컨트롤 플레인·NAT 는 남음 → `enable_*=false` apply) |

## 6. 진행 순서
| 단계 | 누가 | 내용 |
|---|---|---|
| 0 | 사용자 | AWS 계정(루트 MFA, Identity Center 관리자), Databricks 계정(AWS Marketplace 또는 직접 가입), 계정 서비스 주체 OAuth 비밀 |
| 1 | Claude | `bootstrap` apply → `main` plan 검토 → apply (Lambda·VPC·S3·ECR·SSM·예산) |
| 2 | Claude | `enable_databricks_workspace=true` → 워크스페이스. `workspace` 스택 apply |
| 3 | Claude | 학습 코드를 `ml/databricks/` 노트북 3개로 이식(시그니처 포함), Job 실행 → v1 등록 → `enable_serving=true` |
| 4 | Claude | `enable_eks=true` → 기존 Helm 으로 백엔드·프런트·Kafka·모니터링 배포, 서빙 호출 연결 |
| 5 | Claude | GHA: PR plan, main 이미지 푸시·배포 |
| 6 | 함께 | 시연 후 `enable_eks=false`, `enable_databricks_workspace=false` |

## 7. 확인이 필요한 것
- Databricks 계정 플랜(체험판 → Premium)과 고객 관리형 VPC 허용 여부, 체험 크레딧 범위.
- 교차 계정 역할 전파 지연으로 워크스페이스 생성이 처음 실패할 수 있음 → apply 재실행.
- `hashicorp/archive` 프로바이더(Lambda zip)를 새로 추가함.
