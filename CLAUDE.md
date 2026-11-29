# CLAUDE.md — mts-guardian

MTS 장애 손님 보호 시스템. MLOps/LLMOps 취업 포트폴리오 (1인, 기간 제한 없이 전부 구현).
설계 원본: `C:\Users\sun\OneDrive - sunwoo\하나증권\포트폴리오_설계_MTS.md` (결정이 바뀌면 여기도 갱신)
데이터는 합성 데이터 + 공개 시세만 사용.

## 확정된 기술 결정
- 개발 클러스터: WSL2 `Ubuntu-24.04` + Docker + **kind** 클러스터 `mts-guardian` (control-plane 1, worker 2), context `kind-mts-guardian`
- 로컬 레지스트리: `localhost:5001` (컨테이너 `kind-registry`, kind 네트워크 연결됨)
- 배포 클러스터(예정): Hyper-V VM 3대 + kubeadm + containerd + Calico + MetalLB
- ML 파이프라인: **Kubeflow Pipelines 2.18.2** (standalone, `env/platform-agnostic`, ns `kubeflow`), Katib
- 데이터 배치/스케줄: **Airflow** (Helm, KubernetesExecutor, `airflow/dags/`). 드리프트 시 KFP 재학습 실행
- 모델 서빙: KServe / 실험·모델 관리: MLflow
- 메시지 큐: **Apache Kafka (KRaft) + Strimzi 오퍼레이터**. 캐시: Redis (큐 아님)
- 이미지 빌드: 로컬 Docker, 클러스터 안 Kaniko(유지되는 포크) → `localhost:5001`
- 백엔드 FastAPI + Kafka 소비자 워커 / 프론트엔드 Next.js (customer, ops, counselor)
- 원칙: 상태 있는 시스템은 오퍼레이터, 우리 앱은 Helm 차트. 컨테이너는 non-root.
- **LLM: 모든 호출은 LiteLLM Proxy 게이트웨이(ns `llm`, 예정)를 거친다.** 코드는 모델 별칭(`extract-vision`, `explain`, `classify-small`, `agent`, `embed`)만 쓰고 서비스별 가상 키 사용. API 키는 게이트웨이 Secret에만. 가드레일(개인정보 가리기, 인젝션, JSON·숫자·금지 표현·인용 검사), Redis 캐시, Langfuse 기록, 임베딩·소형 분류는 KServe 오픈 모델(CPU). LLM은 숫자를 만들지 않는다(자리표시자). 프롬프트는 `prompts/<작업>/v<번호>.md`. 설계 6-A절, ADR 0010.
- **보안 기준선(ADR 0011, 설계 6-B절):** 최소 권한 RBAC, 기본 거부 NetworkPolicy(외부 송신은 LLM 게이트웨이만, 시연은 Calico), Sealed Secrets + gitleaks, Trivy·SBOM·cosign, Pod Security `restricted`, 개인정보 자동 검사, 감사 기록. 새 매니페스트는 securityContext(non-root, readOnlyRootFilesystem, allowPrivilegeEscalation false, drop ALL)와 리소스 제한을 기본으로 넣는다. 평문 Secret·admin/admin은 kind 개발 한정.
- 결정 기록: `docs/adr/`(설계 결정, 한 장씩), `docs/worklog.md`(날짜별 작업·문제·해결). 결정이나 큰 문제가 생기면 둘 다 갱신.
- 이 기존 클러스터 `kind`(`kind-control-plane`)는 사용자 것이므로 건드리지 않는다.

## WSL 명령 실행 규칙 (중요)
- PowerShell에서 `wsl -- bash -lc "..."`로 넘기면 `$`·따옴표가 깨진다. **스크립트 파일로 저장하고** 실행:
  `wsl -d Ubuntu-24.04 -- bash /mnt/c/<경로>/script.sh`
- Windows에서 쓴 .sh는 CRLF 제거: `sed -i 's/\r$//' file.sh`
- kubectl은 `~/.local/bin` → 스크립트 안에서 `export PATH="$HOME/.local/bin:$PATH"`
- **WSL은 명령이 끝나면 유휴 종료되어 kind 노드도 멈춘다.** 작업 중엔 백그라운드로 `wsl -d Ubuntu-24.04 -- sleep infinity`를 띄워 둔다. 노드가 멈췄으면 `deploy/kind/start.sh`. 재시작 직후 RBAC Forbidden은 1분 정도 기다리면 풀린다.
- 출력은 필요한 줄만 남긴다 (`| tail`, `--no-headers`) — 토큰 절약.

## 진행 상태
- [x] kubectl, docker 그룹, kind + 레지스트리, KFP 설치 요청
- [x] KFP 정상화 · 데모 파이프라인(`ml/pipelines/demo_detection.py`, `ml/run_in_docker.sh`) · UI(`deploy/kfp/ui.sh`, http://localhost:8090) · 스크린샷(`docs/capture/capture.sh`)
- KFP SDK venv: WSL `~/venvs/kfp` (kfp 2.18.2)
- 세션이 끊겼다 이어지면, 작업을 맡기기 전에 파일 수정 시각과 실행 중 프로세스부터 확인한다 (2026-11-29 이전 세션이 백그라운드로 계속 돌아 같은 작업이 두 벌 생긴 적 있음)
- [x] Kafka(Strimzi 1.3.1, Kafka 4.3.2 KRaft): ns `kafka`, 클러스터 `mts-kafka`(노드풀 `dual-role` 3대), bootstrap `mts-kafka-kafka-bootstrap.kafka.svc:9092`, 토픽 `app-telemetry`(6p, 7d)·`order-attempts`(3p)·`incident-events`(3p) 복제 3. `deploy/kafka/` (install.sh, verify.sh), 송수신 검증 완료
- [x] Airflow(차트 1.22.0, Airflow 3.2.2, KubernetesExecutor): ns `airflow`, 이미지 `localhost:5001/mts-airflow:20261129-025923`(DAG+컴파일된 KFP 파이프라인 포함, MLflow 연동 버전; `trigger_kfp_retrain`이 MLflow `incident-detector`에 새 버전 등록, 파라미터 mlflow_uri/min_recall), UI http://localhost:8091 (admin/admin 개발전용, `deploy/airflow/ui.sh`), DAG `market_data_daily`·`trigger_kfp_retrain` 실행 성공 확인. `deploy/airflow/` (build.sh, install.sh, ui.sh, values-kind.yaml)
- [x] MLflow 3.18.0(직접 만든 차트 `deploy/helm/mlflow/`, 공식 postgres:17 + 프록시 아티팩트 PVC): ns `mlflow`, 서비스 `mlflow.mlflow.svc.cluster.local:5000`, 이미지 `localhost:5001/mts-mlflow:3.18.0-1`, UI http://localhost:8092 (`deploy/mlflow/ui.sh`). KFP 데모 파이프라인이 실험 `mts-detection`에 기록, 모델 `incident-detector`에 alias `staging`/`production`.
- [x] KServe v0.21.0 (Helm `kserve-crd`+`kserve-resources`, **RawDeployment** 모드, Knative/Istio 없음, canary 분할 불가) + cert-manager v1.21.3: ns `kserve`(컨트롤러)·`serving`, InferenceService `incident-detector`(커스텀 predictor `localhost:5001/mts-detector:0.1.0`, 코드 `serving/predictor/`, 시작 시 `models:/incident-detector@production` 로드, 응답에 `model_version`). 엔드포인트 `http://incident-detector-predictor.serving.svc.cluster.local/v1/models/incident-detector:predict`, 포트포워딩 `deploy/kserve/ui.sh` → 127.0.0.1:8093. 롤백 = MLflow alias 이동 + `deploy/kserve/restart.sh` (`kubectl rollout restart`는 KServe가 되돌려 안 됨). `deploy/kserve/` (install/build/ui/predict/restart.sh, isvc.yaml, sample.json)
- [x] Katib v0.19.0 (standalone, kustomize): ns `kubeflow`(katib-controller/db-manager/mysql/ui, KFP mysql과 이름 충돌 없음), Experiment `incident-detector-tuning`(random, 12 트라이얼 전부 성공) → 최적 f1 0.9796 (n_estimators 113, contamination 0.0105, max_samples 0.622). 트라이얼 이미지 `localhost:5001/mts-katib-trial:0.1.0`(`ml/tuning/`), 컨테이너에 `command` 명시 필수(컨트롤러가 localhost:5001 조회 불가). UI http://127.0.0.1:8094/katib/ (`deploy/katib/ui.sh`), 최적값 MLflow 실험 `mts-detection-tuning` 기록(`deploy/katib/best_to_mlflow.py`). `deploy/katib/` (install/build/ui.sh, experiment.yaml)
- [x] 클러스터 안 이미지 빌드: Kaniko 포크 `ghcr.io/osscontainertools/kaniko:v1.29.2`(Chainguard는 유료라 제외), ns `build`(PSA baseline)·SA `image-builder`. `deploy/build/build-in-cluster.sh <ctx-dir> <name:tag>`(tar를 stdin으로, 푸시 `kind-registry:5000`, 호스트에선 `localhost:5001`), `build-job.yaml`(파이프라인용 템플릿, 미연결). 빌더만 root+최소 capability, 결과 이미지는 non-root. `mts-detector:incluster-20261129-042308` 빌드·실행 확인
- [x] 모니터링 kube-prometheus-stack 94.2.1 (ns `monitoring`): Grafana http://127.0.0.1:8095 (admin, 비밀번호는 Secret `grafana-admin`), Prometheus 8096 (`deploy/monitoring/ui.sh`). Kafka(JMX+kafka-exporter)·KServe predictor 수집, 대시보드 3개·PrometheusRule(`rules.yaml`), kind에서 controller-manager/scheduler/etcd/kube-proxy 타깃은 꺼 둠. Airflow statsd·MLflow 메트릭은 미수집. `deploy/monitoring/`
- [x] Langfuse(차트 2.3.0, 앱 4.83.0): ns `langfuse`, 공식 postgres:17·clickhouse-server·valkey·SeaweedFS 이미지(Bitnami/MinIO 없음, ClickHouse는 직접 만든 단일 StatefulSet). 클러스터 안 주소 `http://langfuse-web.langfuse.svc.cluster.local:3000`(LiteLLM `LANGFUSE_HOST`), UI 포트포워딩 `deploy/langfuse/ui.sh` → 127.0.0.1:8097. Secret `langfuse-init`(로그인 이메일·비밀번호, 프로젝트 public/secret 키), `langfuse-secrets`(nextauth/salt/encryption), `langfuse-{postgresql,redis,clickhouse,s3}-auth`. 테스트 트레이스 검증(v4는 `/api/public/traces` 404 → `/api/public/v2/observations`). SDK venv WSL `~/venvs/langfuse`(langfuse 5.2.0). `deploy/langfuse/`
- [x] LiteLLM v1.111.1 게이트웨이(ns `llm`, digest 고정 이미지 `localhost:5001/litellm:v1.111.1`, postgres:17): `http://litellm.llm.svc.cluster.local:4000`, 별칭 `extract-vision` → `gemini/gemini-3.5-flash`(무료 등급; 2.5-flash 404, 3.8-flash 503 과부하), 앱 키 Secret `llm/llm-app-key`(LLM_API_KEY, LLM_GATEWAY_URL; extract-vision만, rpm 10, 예산 5달러), 제공사 키는 사용자가 `set-provider-key.sh`로만. Langfuse `langfuse_otel` 콜백 기록 확인. 포트포워딩 `deploy/llm/ui.sh` → 127.0.0.1:4000. `deploy/llm/`, setup.md 23절
- [x] 배포 클러스터 Hyper-V kubeadm: VM `k8s-cp`/`k8s-w1`/`k8s-w2`(10.10.0.10–12, 스위치 `k8s-internal`, NAT 10.10.0.0/24), k8s v1.35.11·containerd 2.2.1·Calico v3.33.1·MetalLB v0.16.2(10.10.0.200–220)·local-path v0.0.37. kubeconfig `~/.kube/mts-kubeadm.conf`(kind와 분리; 쓸 때 `export KUBECONFIG=...`), SSH 키 WSL `~/.ssh/mts_k8s`, 사용자 `k8s`(NOPASSWD sudo). WSL→VM은 Windows IP 전달 필요(`01-network.ps1`). VM 생성·삭제는 사용자가 관리자 PowerShell로. `deploy/kubeadm/`, setup.md 22절. WSL 메모리 상한 `.wslconfig` 22GB
- [ ] 11단계 구현 (설계 문서 7절)

## 세션 분담 (2026-11-29 사용자 결정)
- **플랫폼 세션**: 클러스터·인프라 설치(`deploy/`, `docs/adr/` 플랫폼 관련). **구현 세션**: 앱 코드(`backend/`, `frontend/`, `ml/`, `scripts/`, `airflow/dags/`).
- 공유 문서(`docs/setup.md`, `docs/worklog.md`, `CLAUDE.md`)는 고치기 직전에 다시 읽고, 자기 절만 추가한다. 절 번호가 겹치면 뒤에 추가하는 쪽이 번호를 바꾼다.
- 커밋은 자기 파일만 `git add <경로>`로 올린다. `git add -A` 금지. 공유 문서는 각자 작업 단위가 끝날 때 커밋하고, 커밋 전에 `git diff`로 상대 수정이 섞였는지 확인한다.

## 문서
- `docs/setup.md`: 사용자가 혼자 따라 할 수 있는 설정 가이드. 설치 단계를 추가할 때마다 같은 형식(어디서 → 명령 → 설명 → 확인)으로 갱신.
