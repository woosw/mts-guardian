# MTS Guardian — AWS 클라우드 구성 포트폴리오

증권 MTS 장애 보상 청구를 자동으로 검증하고, 이상 청구를 ML 로 골라내는 서비스의 클라우드 기반.
**Terraform 으로 모든 자원을 코드화**하고, **GitHub Actions + OIDC 로 저장된 키 없이** 배포했다.

- 아키텍처 그림: [`../network.drawio`](../network.drawio) (페이지 "단독" = 현재 구성, "hub-spoke" = 다계정 설계안)
- 코드: `cloud/terraform/` (모듈 `modules/`, 환경 `envs/dev/10~50`), 워크플로 `.github/workflows/terraform.yml`
- 이 폴더의 `*.txt` = 실제 plan·apply·시험 로그 (계정 ID·메일은 가림)

## 1. 목표 아키텍처와 적용 상태

✅ 적용 (CI apply 로그 있음) · 🔶 코드 완성, 조직 정책으로 보류 · 📐 코드 완성, 비용 때문에 평소 꺼둠

| 구성 요소 | 상태 | 근거 |
|---|---|---|
| 상태 저장소 (S3 버전 관리·암호화·잠금 파일) | ✅ | `00-`, `01-bootstrap-*.txt` |
| 10-foundation: 데이터·감사 버킷, ECR, SSM, 예산, SNS, OIDC 역할 | ✅ 35개 | `plan-`/`apply-10-foundation.txt` |
| 보안 기본값: CloudTrail(다중 리전·로그 검증), EBS 기본 암호화, 계정 S3 공개 차단, 모든 버킷 HTTPS 강제 | ✅ | 같은 로그 |
| 20-network: VPC /16, 서브넷 8개(2개 영역), VPC Flow Logs(REJECT → 감사 버킷), S3 게이트웨이 엔드포인트 | ✅ | `ci-apply-20-network.txt` |
| NAT 게이트웨이 | 📐 | Databricks 시험 때 켰다가 CI 로 내림 |
| 40-ops: 청구 수집 S3 → SQS(+DLQ) → Lambda, 비용 차단·승격 훅 Lambda, 알람 | ✅ | `ci-apply-40-ops.txt`, `e2e-claims-ingest.txt` |
| Databricks ML (서버리스 워크스페이스, Unity Catalog, MLflow) | ✅ | `databricks-ml.txt` |
| Databricks 고객 관리형 VPC 워크스페이스 (30-platform) | 🔶 | §5 사례 4 |
| EKS (백엔드·프런트·모니터링), 모델 서빙 카나리 | 📐 | 모듈 테스트, plan |
| GuardDuty, IAM Access Analyzer | 🔶 | 조직 SCP 가 TagResource 거부 |
| Hub-spoke (Transit Gateway 중앙 출구) | 🔶 | 조직 SCP 가 TGW 생성 거부 → 설계안 |

`enable_*` 변수만 바꾸면 보류·꺼둔 구성이 그대로 적용되는 구조다 (`envs/dev/dev.tfvars`).

## 2. Terraform 설계

- **컴포넌트 분리**: `bootstrap → 10-foundation → 20-network → 30-platform → 40-ops → 50-databricks`.
  상태 파일을 나눠 영향 범위를 줄이고, 뒤 컴포넌트는 `terraform_remote_state` 로 앞 출력만 읽는다.
- **재사용 모듈** 10여 개 (`s3-bucket`, `vpc`, `eks-cluster`, `lambda-function`, `databricks-*` …).
  `s3-bucket` 하나에 암호화·공개 차단·버전 관리·HTTPS 강제를 기본값으로 넣어 모든 버킷이 같은 기준을 따른다.
- **원격 상태**: S3 백엔드 + `use_lockfile` (DynamoDB 없이 S3 잠금), 암호화.
- **변수 관리**: 공용 값은 `dev.tfvars` 로 커밋, 개인정보·계정 ID 는 `secret.tfvars`(커밋 안 함) 또는 CI 시크릿.
- **검사**: `terraform fmt`·`validate`(모든 모듈), `terraform test`(mock provider), checkov 정적 보안 검사.

## 3. CI/CD (GitHub Actions)

```
PR        → check(fmt·validate·test·checkov·Lambda 문법) → plan(컴포넌트별 matrix, 읽기 전용 역할) → PR 댓글
main push → check → plan → [Environment "dev" 승인] → apply 10→20→30→40 (검토한 plan 파일 그대로)
```

- **키 없는 인증**: AWS 는 GitHub OIDC → IAM 역할. plan 역할은 ReadOnly + 잠금 파일 쓰기만,
  apply 역할은 `environment:dev` 토큰만 맡을 수 있다 (승인 없이는 쓰기 권한 자체가 없음).
  Databricks 도 서비스 주체 **federation policy** 로 같은 GitHub OIDC 토큰을 쓴다 → 저장소에 비밀 0개.
- **plan = apply 보장**: plan 이 만든 `tfplan`(+ Lambda zip) 을 아티팩트로 넘겨 apply 가 그대로 적용.
- **승인 한 번**: Environment 승인은 job 마다 걸려서, apply 를 job 하나로 묶고 컴포넌트 순서대로 돈다.
- **동시 실행 방지**: `concurrency` 로 같은 브랜치 실행을 줄 세움 (apply 중 끊기지 않게).

## 4. 동작 검증

- **청구 수집 종단 시험** (`e2e-claims-ingest.txt`): 정상 2건 + 오류 2건을 `inbox/` 에 올림 →
  `validated/` 2건, `quarantine/` 2건(오류 사유 포함), DLQ 0건, Lambda 처리 약 220ms.
- **ML** (`databricks-ml.txt`): 후보 6개(로지스틱 회귀·HistGradientBoosting)를 MLflow 중첩 실행으로 기록,
  검증 PR-AUC 로 선택, 시험 세트에서 규칙 기준선과 비교 (PR-AUC 1.000 vs 0.902) →
  Unity Catalog 모델 `claim_anomaly` v1 에 `champion` 별칭. 서버리스 Job 으로 재실행 가능.
  합성 데이터라 점수가 높게 나온다는 점과 다음 단계(난이도 조정, 시간 기준 분할)를 함께 기록했다.

## 5. 문제 해결 사례

| # | 증상 | 원인 찾기 | 해결 |
|---|---|---|---|
| 1 | 샌드박스 계정에서 대부분 서비스 AccessDenied | 에러의 SCP ID → 조직 정책이 시드니 외 리전 전부 거부 | 모든 컴포넌트 리전 변수화, 시드니로 이전 |
| 2 | GitHub OIDC `AssumeRoleWithWebIdentity` 거부 | CloudTrail 로 실제 토큰 sub 확인 → 저장소가 소유자·저장소 숫자 ID 가 들어간 변경 불가 sub 형식 | `github_oidc_sub_prefix` 변수로 신뢰 정책 조건 수정 |
| 3 | 첫 CI 에서 뒤 컴포넌트 plan 실패 ("Unable to find remote state"), apply 때 Lambda zip 없음 | plan matrix 가 앞 컴포넌트 apply 전에 돎 / apply 는 다른 러너 | 선행 미적용이면 건너뛰고 다음 실행에서 plan, 상태 파일이 없으면 빈 상태라도 한 번 apply, 아티팩트에 `.build/` 포함 |
| 4 | Databricks 고객 관리형 VPC 워크스페이스: 자격 증명 검증 실패 | 계정 API 인증(invalid_client)은 서비스 주체·역할 설정으로 해결, 이후 "cross account IAM role" 검증 실패. 신뢰 정책·외부 ID 정상인데 CloudTrail·감사 버킷 로그에 Databricks 의 AssumeRole 시도가 전혀 없음 → 조직 수준 정책이 외부 계정의 역할 사용을 막는 것으로 판단 | 조직 관리자 예외 요청 대상으로 정리, 비용 자원은 CI 로 내리고 ML 은 같은 계정의 서버리스 워크스페이스로 진행 |
| 5 | GuardDuty·Access Analyzer 생성 실패 | 에러 메시지의 SCP 가 `TagResource` 거부 (조직이 중앙 관리) | 토글 변수로 끄고 이유를 tfvars 주석에 남김 |

## 6. 보안 점검 (Well-Architected 보안 원칙 기준)

| 원칙 | 적용 |
|---|---|
| 강한 신원 기반 | CI 는 장기 키 없이 OIDC 임시 자격 증명. plan/apply 역할 분리, apply 는 승인된 환경만. 초기 bootstrap 용 로컬 키는 CI 전환 뒤 비활성화 대상 |
| 추적성 | CloudTrail 다중 리전 + 로그 파일 검증, VPC Flow Logs, 감사 버킷 90일 보관 |
| 모든 계층 보안 | 사설 서브넷 워크로드, 보안 그룹 최소 개방, S3 게이트웨이 엔드포인트 |
| 데이터 보호 | 모든 버킷 SSE·공개 차단·HTTPS 강제, EBS 기본 암호화. EKS 모듈(📐)은 secrets KMS 봉투 암호화·IMDSv2 강제·노드 디스크 암호화 포함 |
| 사고 대비 | 예산·DLQ 알람 → SNS, 비용 차단 Lambda (EKS 노드 0대, Databricks 클러스터 종료) |

checkov 남은 지적: SSM·ECR 의 KMS CMK 사용(CKV_AWS_337/136), CloudTrail SNS(CKV_AWS_252), SNS 암호화(CKV_AWS_26),
관리자 정책 사용(CKV_AWS_274 — apply 역할, 승인 게이트로 보완). 현재는 보고만(soft fail) 하고 다음 단계에서 CMK 도입 예정.

## 7. 비용 관리

- 상시 자원은 거의 무료 수준 (S3·Lambda·SQS·SSM·CloudTrail 첫 사본).
- 시간 과금 자원(NAT·EKS·Databricks 클래식)은 `enable_*` 토글로 시연 때만 켜고 CI 로 내린다.
- AWS Budgets 알림 + 매일 밤 비용 차단 Lambda.
