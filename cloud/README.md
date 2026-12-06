# MTS Guardian 클라우드판: Databricks on AWS + EKS + Lambda (Terraform)

kind 클러스터 구성을 AWS 로 옮긴다. 모든 클라우드 자원은 Terraform 으로 만든다.
예산: 월 2~3만 원. 상시 켜 두는 것은 거의 0, **EKS·NAT·Databricks 클러스터는 시연 때만** 켠다.

**리전: `ap-southeast-2` (시드니).** 계정이 조직 SCP 로 시드니만 허용한다. 서울로 옮길 때는 `dev.tfvars` 의 `region` 과 각 컴포넌트 백엔드 `region` 만 바꾸면 된다.
같은 SCP 가 `access-analyzer:TagResource`·`guardduty:TagResource` 를 막아 두 기능은 코드만 두고 `enable_*=false`.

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
| CI/CD | GitHub Actions + OIDC (`.github/workflows/terraform.yml`, 아래 5절) | 그대로 |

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
- **단독 모드** (`enable_hub=false`, 기본): 20-network 에서 `enable_nat=true` 일 때만 스포크 자체 NAT 1개.
- **hub-spoke 모드** (`enable_hub=true`): 스포크 NAT 없음, 기본 경로 → TGW → 허브 Egress VPC NAT. 스포크를 늘릴 땐 `network/vpc` 모듈을 하나 더(예: prod `10.21.0.0/16`) 부르고 `spoke_cidrs` 에 추가.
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
`{프로젝트}-{환경}-{구성요소}` = `mts-guardian-dev-eks`, `mts-guardian-dev-cost-guard` …
버킷은 계정 ID 접미사, SSM 은 `/mts-guardian/dev/<이름>`, UC 는 밑줄(`mts.mts_guardian.claim_anomaly`).
공통 태그 `Project`·`Env`·`ManagedBy`·`Owner`·`Component` (provider `default_tags`).

## 4. Terraform 구조 — 범용 모듈 + 환경별 컴포넌트

```
cloud/
  lambda/{cost_guard,promotion_hook,claims_ingest}/handler.py
  terraform/
    bootstrap/                  상태 버킷 (처음 한 번, 로컬 상태)
    modules/                    프로젝트 이름이 없는 범용 모듈 (다른 업무에서 그대로 사용)
      network/vpc               서브넷 map → 영역별 생성, NAT/TGW 출구, S3 엔드포인트 (+ tests/)
      network/hub               TGW + Egress VPC (network/vpc 재사용)
      s3-bucket                 공개 차단·암호화·수명 주기·정책 기본값
      eks-cluster               노드 그룹 map, 애드온, Pod Identity map, 관리자 액세스
      lambda-function           코드 폴더 zip, 실행 역할, 로그, Function URL
      databricks-aws-workspace  교차 계정 역할·루트 버킷·네트워크·워크스페이스
      databricks-uc-storage     UC 버킷 + Databricks 가 맡는 IAM 역할 (+ 읽기 전용 접두사)
      budget-alert              예산 + SNS
    envs/dev/                   이 프로젝트: 모듈 조합 + 값만. 컴포넌트마다 상태 파일 분리
      10-foundation             데이터 버킷, ECR, SSM, 예산, 알림, GitHub OIDC
      20-network                스포크 VPC (+ 허브)
      30-platform               EKS, Databricks 워크스페이스, UC 저장소
      40-ops                    Lambda 3종 + 트리거
      50-databricks             storage credential·external location·카탈로그, 학습 Job, 서빙
      dev.tfvars                모든 컴포넌트 공용 값 (커밋, 비밀 없음)
      secret.tfvars             알림 메일·상태 버킷 (gitignore, CI 에서는 Secret/Variable)
    validate.sh                 계정 없이 fmt·validate(14곳)·terraform test·Lambda 문법 검사
```

원칙:
- 모듈 안에는 프로젝트 이름·환경 값이 없다. 켜고 끄기(`count`)는 컴포넌트가 모듈을 부를지로 결정.
- 모듈마다 `required_providers`, 입력 `validation`, 조합 검사(`precondition`)를 둔다.
- 컴포넌트끼리는 `terraform_remote_state` 로 출력만 읽는다 (번호 순서대로 apply).
- 백엔드 버킷은 코드에 두지 않고 `terraform init -backend-config="bucket=<상태 버킷>"`.
- 모듈을 다른 저장소에서 쓸 때는 git 태그로 고정: `source = "git::https://…//cloud/terraform/modules/s3-bucket?ref=v0.1.0"`.

토글 (기본값):
| 컴포넌트 | 변수 | 기본 | 켜면 |
|---|---|---|---|
| 20-network | `enable_nat` / `enable_hub` | false | 자체 NAT / TGW + 허브 NAT |
| 30-platform | `enable_eks` | false | EKS + 스팟 t3.medium 2대 |
| 30-platform | `enable_databricks` | false | 워크스페이스 + UC 저장소 |
| 40-ops | `enable_cost_guard` / `enable_promotion_hook` / `enable_claims_ingest` | true | Lambda 3종 (무료 한도) |
| 50-databricks | `enable_serving` | false | 모델 v1 등록 후 엔드포인트 |

사용:
```bash
cd cloud/terraform/envs/dev/10-foundation
terraform init -backend-config="bucket=mts-guardian-tfstate-<계정ID>"
terraform plan -var-file=../dev.tfvars -out tfplan && terraform apply tfplan
# 20 → 30 → 40 → 50 순서. 지울 땐 역순 destroy.
```

## 5. CI/CD — GitHub Actions, 저장된 AWS 키 없음

```
PR        → check → plan(컴포넌트 4개 병렬, 읽기 전용 역할) → PR 댓글에 요약
main push → check → plan → [Environment dev 승인] → apply 10 → 20 → 30 → 40 (같은 plan 파일)
```

| 단계 | 내용 |
|---|---|
| check | `fmt -check`, 모듈·컴포넌트 전체 `validate`, `terraform test`(mock provider), checkov(보고만), Lambda `py_compile` |
| plan | OIDC 로 **plan 역할**(ReadOnlyAccess + `*.tflock` 쓰기) 수임. `tfplan` 과 Lambda zip(`.build/`)을 아티팩트로 보관 |
| apply | `environment: dev` — 승인자 지정, `main` 브랜치만. OIDC 로 **apply 역할** 수임. 승인 한 번에 번호 순서대로 적용 |

- **OIDC 신뢰 조건**: 두 역할 모두 `aud = sts.amazonaws.com`. plan 역할은 `sub` 가 `pull_request`·`ref:refs/heads/main`, apply 역할은 `environment:dev` 일 때만 수임 가능. 이 저장소는 불변 ID 형식(`repo:<owner>@<id>/<repo>@<id>:…`)이라 `github_oidc_sub_prefix` 로 지정.
- 선행 컴포넌트 상태가 없으면 그 컴포넌트는 건너뛰고, 변경이 없어도 상태 파일이 없으면 한 번 apply 해서 만든다.
- 저장소 설정: Variables `AWS_PLAN_ROLE_ARN`·`AWS_APPLY_ROLE_ARN`·`TF_STATE_BUCKET`, Secret `TF_ALERT_EMAIL` (값은 10-foundation 출력).
- 기록: [docs/portfolio/](docs/portfolio/) — bootstrap·foundation 로컬 apply, 20-network·40-ops CI apply, claims-ingest 종단 시험(정상→`validated/`, 오류→`quarantine/`, DLQ 0).

### 계정 보안 기본값 (10-foundation 외)
- EBS 기본 암호화, 계정 S3 공개 차단, 모든 버킷 HTTPS 강제(`DenyInsecureTransport`).
- CloudTrail 다중 리전 + 로그 파일 검증, VPC Flow Logs(REJECT, parquet) → 감사 버킷(90일).
- EKS: 시크릿 KMS 암호화, 컨트롤 플레인 audit·authenticator 로그, 노드 IMDSv2(hop 1)·gp3 암호화.

## 6. 비용 (시드니, 대략)
| 상태 | 비용 |
|---|---|
| 평소 (VPC·S3·ECR·SSM·Lambda·예산) | 월 1달러 미만 |
| 12시간 시연 (EKS 2노드 스팟 + NAT + Databricks 클러스터 자동 종료 + 서빙) | 약 7~10달러 |
| 잊고 켜 둔 경우 | cost-guard 가 매일 밤 노드 0대·클러스터 종료 (컨트롤 플레인·NAT 는 남음 → `enable_*=false` apply) |

## 7. 진행 순서
| 단계 | 누가 | 내용 |
|---|---|---|
| 0 | 사용자 | AWS 계정(루트 MFA, IAM 관리자 — 무료 플랜이라 Identity Center 없음), Databricks 계정, 계정 서비스 주체 OAuth 비밀 |
| 1 ✅ | Claude | `bootstrap`·10-foundation(로컬) → 20-network·30-platform·40-ops(CI 승인 apply), claims-ingest 시험 통과 |
| 2 | Claude | 20-network `enable_nat=true` → 30-platform `enable_databricks=true` → 50-databricks |
| 3 | Claude | 학습 코드를 `ml/databricks/` 노트북 3개로 이식(시그니처 포함), Job 실행 → v1 등록 → `enable_serving=true` |
| 4 | Claude | 30-platform `enable_eks=true` → 기존 Helm 으로 백엔드·프런트·Kafka·모니터링 배포, 서빙 호출 연결 |
| 5 ✅ | Claude | GHA: PR 에서 컴포넌트별 plan(파일 저장) → Environment 승인 → 같은 plan 파일로 apply |
| 6 | 함께 | 시연 후 `enable_eks=false`, `enable_databricks=false`, `enable_nat=false` |

## 8. 확인이 필요한 것
- Databricks 계정 플랜(체험판 → Premium)과 고객 관리형 VPC 허용 여부, 체험 크레딧 범위.
- 교차 계정 역할 전파 지연으로 워크스페이스 생성이 처음 실패할 수 있음 → apply 재실행.
- `hashicorp/archive` 프로바이더(Lambda zip)를 새로 추가함.
