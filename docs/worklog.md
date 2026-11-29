# 작업 일지

날짜별로 무엇을 했고, 무엇이 막혔고, 어떻게 풀었는지. 블로그 글과 회고의 재료.
설치 절차는 [setup.md](setup.md), 결정 이유는 [adr/](adr/README.md).

---

## 2026-11-27 (금) 기획
- 공모전 기획안(MTS 장애 손님 보호)을 MLOps/LLMOps 포트폴리오로 바꾸는 설계 작성.
- 비교안으로 랩어카운트 점검 시스템도 설계했으나, 제출 기획서와 맞추기 위해 MTS 안으로 결정.

## 2026-11-28 (토) 저장소 뼈대
- 코드 위치를 OneDrive 밖 `C:\finllm\mts-guardian`으로 결정 (동기화 부하, 한글·공백 경로, 회사 계정 클라우드 문제).
- 1차 뼈대: Python 패키지, README, pyproject, docker-compose 초안, CI.

## 2026-11-29 (일) 플랫폼 구축
**범위 확정**
- 기간 제한 없이 전부 구현. 쿠버네티스 + Kubeflow, 백엔드(FastAPI) + 프론트엔드(Next.js) 추가.
- 저장소를 모노레포(`backend/ frontend/ ml/ deploy/ docs/`)로 재배치.
- 클러스터: kind(개발) + Hyper-V kubeadm(배포) → [ADR 0001](adr/0001-kind-dev-kubeadm-deploy.md)
- Airflow 추가([0003](adr/0003-airflow-and-kfp-split.md)), 메시지 큐를 Redpanda에서 Kafka(Strimzi)로 변경([0004](adr/0004-kafka-strimzi-redis-cache.md)).

**환경**
- WSL2 Ubuntu 24.04에 이미 docker, kind가 있었음. kubectl은 `~/.local/bin`에 sudo 없이 설치(체크섬 검증).
- 막힘: docker.sock 권한 거부 → 사용자가 `usermod -aG docker` + `wsl --shutdown`. ([0006](adr/0006-container-privileges.md))
- kind 클러스터 `mts-guardian`(노드 3) + 로컬 레지스트리 `localhost:5001` 생성, 이미지 왕복 테스트 통과.

**Kubeflow Pipelines 2.18.2**
- 단독 설치([0002](adr/0002-kfp-standalone.md)).
- 막힘 1: **명령이 끝나면 WSL이 유휴 종료**되어 kind 노드가 `Exited (128)` → 작업 중 `sleep infinity`로 WSL 유지, `deploy/kind/start.sh` 작성.
- 막힘 2: 재시작 후 kube-proxy `too many open files` → inotify 한도 512로 상향.
- 막힘 3: WSL에 python3-venv, pip 없음 → 사용자가 apt 설치. 컨테이너 안에서 SDK를 돌리는 `ml/run_in_docker.sh`도 마련.
- 막힘 4: 포트 8080이 kind 매핑과 겹쳐 SDK 연결 끊김 → UI는 8090.
- 사고: 세션이 끊겼다 이어지는 사이 이전 세션이 백그라운드로 계속 돌아 **같은 작업이 두 벌** 생김 → 내용이 충실한 쪽(`demo_detection.py`)만 남기고 정리. 이후 "재개 시 파일 시각·프로세스 먼저 확인" 규칙 추가.
- 데모 파이프라인: 합성 신호 생성 → Isolation Forest 학습 → 평가(recall, precision, 탐지 지연). 스크린샷 3장.

**Helm v4.3.2, Kafka (Strimzi 1.3.1, Kafka 4.3.2 KRaft)**
- 노드풀 3대(controller+broker), 토픽 3개, 송수신 검증 통과.
- 막힘: PowerShell 인코딩으로 스크립트 한글이 `?`로 깨짐 → UTF-8로 다시 씀.

**Airflow 3.2.2 (chart 1.22.0, KubernetesExecutor)**
- DAG를 이미지에 포함([0009](adr/0009-airflow-baked-dags.md)). `market_data_daily`, `trigger_kfp_retrain` 성공.
- 막힘 1: kfp 설치가 Airflow 의존성 버전을 바꿔 import 실패 → constraints 버전으로 재고정.
- 막힘 2: `helm --wait`가 마이그레이션 훅과 교착 → `useHelmHooks: false`.
- 막힘 3: 재배포 시 Job이 immutable이라 upgrade 실패 → install.sh에서 Job 선삭제.
- 막힘 4: 중단된 작업 기록 때문에 스케줄러 재시작 반복 → 해당 기록을 실패 처리.
- 한계: 끝난 작업의 로그를 UI에서 못 봄(로그 저장소 없음).

**MLflow 3.18.0**
- Postgres 17 + 프록시 아티팩트 PVC, 자체 Helm 차트([0007](adr/0007-mlflow-storage.md)).
- KFP 파이프라인을 생성 → 학습 → 평가 → 승격으로 확장. `incident-detector`에 `staging`/`production` 별칭.
- 막힘: MLflow 3 작업 실행기가 2GB에서도 OOM → 기능 끔. skops 미설치 → cloudpickle 저장.
- **Airflow → KFP → MLflow 전 구간 연결 확인**: DAG 실행 → KFP 실행 → 모델 v3 등록·승격. KFP 캐시 때문에 첫 실행에 새 버전이 안 생겨 `enable_caching=False`.

**KServe v0.21.0 (RawDeployment) + cert-manager v1.21.3**
- 직접 만든 예측 서버(`serving/predictor/`)가 시작 시 `incident-detector@production`을 MLflow에서 불러와 서빙. 응답에 모델 버전 포함. ([0008](adr/0008-kserve-raw-alias-rollback.md))
- **롤백 시연 통과:** production 별칭 v3 → v1 → v3, 응답의 `model_version`이 따라 바뀜.
- 막힘 1: 차트 이름이 `kserve`가 아니라 `kserve-resources`.
- 막힘 2: `kubectl rollout restart`를 KServe 컨트롤러가 되돌림 → ISVC 어노테이션 패치로 재시작(`restart.sh`).
- 한계: Raw 모드라 카나리 분할·0으로 축소 없음, 인그레스 없음(URL이 example.com), 재시작 후 포트포워딩 재생성 필요.

**Katib v0.19.0 (standalone)**
- kustomize `katib-standalone`을 `kubeflow` 네임스페이스에 설치(KFP mysql과 이름 충돌 없음 확인). 장애 감지기 IsolationForest 하이퍼파라미터 탐색 Experiment `incident-detector-tuning`(random, 12개/병렬 3, StdOut 수집) 실행 → 12개 전부 성공, 최적 f1 0.9796 (n_estimators 113, contamination 0.0105, max_samples 0.622). 최적값을 MLflow `mts-detection-tuning`에 기록. UI 8094.
- 막힘: 트라이얼 파드가 안 생김 — 컨트롤러가 `command` 없는 이미지의 ENTRYPOINT를 `localhost:5001`에서 조회하다 실패(컨트롤러 파드엔 그 주소가 없음) → 컨테이너에 `command` 명시로 해결.
- 한계: 트라이얼 코드는 KFP 컴포넌트와 합성 데이터 로직을 복제(컴포넌트가 함수 안 import 구조라). 최적 파라미터를 KFP 학습에 자동 반영하지는 않음(수동 기록만). 합성 데이터라 F1이 낙관적.

**클러스터 안 이미지 빌드 (Kaniko 포크)**
- Chainguard Kaniko는 pull 시 FORBIDDEN(유료)이라 제외, `ghcr.io/osscontainertools/kaniko:v1.29.2` 선택(BuildKit rootless는 seccomp/AppArmor Unconfined가 필요해 예비). ADR 0006 결정과 같은 방향.
- ns `build` + SA `image-builder`(RBAC 없음), PSA baseline 강제. 컨텍스트는 `tar czf`를 `kubectl run -i`의 stdin으로. `deploy/build/build-in-cluster.sh serving/predictor mts-detector:incluster-<ts>` → `kind-registry:5000`에 푸시(파드에서 DNS 해석됨, 평문 HTTP는 `--insecure`), 약 85초. `localhost:5001`에서 태그 확인, 새 이미지로 파드 실행(`import kserve, mlflow` ok, uid 1000).
- 막힘: `tar://stdin`에 비압축 tar를 보내 `gzip: invalid header` → `-czf`로 해결. 완화한 보안: 빌더는 root + 최소 capability, 루트 FS 쓰기 가능(PSA baseline). 결과 이미지는 non-root. `deploy/build/build-job.yaml` Job 템플릿 추가(미연결).

**모니터링 (kube-prometheus-stack 94.2.1, 앱 v0.95.2)**
- ns `monitoring`. Prometheus 보관 3일·PVC 5Gi, Grafana 관리자 비밀번호는 install.sh가 만든 Secret `grafana-admin`(기본값 미사용). kind에서 controller-manager/scheduler/etcd/kube-proxy 타깃과 규칙을 꺼서 영구 down 0. 타깃 27개 전부 up.
- Kafka CR에 `metricsConfig`(Strimzi 예제 JMX 설정 ConfigMap)와 `kafkaExporter` 추가 → 브로커 롤링 재시작. PodMonitor 3개(브로커, kafka-exporter, KServe predictor). predictor는 kserve SDK `/metrics`(`request_predict_seconds_*`)가 이미 제공됨. Airflow statsd는 꺼져 있고 MLflow는 `/metrics` 404 → 둘 다 미수집(미변경).
- 대시보드 3개(Strimzi Kafka, Strimzi Kafka Exporter, MTS Guardian Platform)를 사이드카 ConfigMap으로, PrometheusRule 8개(규칙 오류 없음, 현재 firing은 Watchdog뿐). `ui.sh`로 Grafana 8095, Prometheus 8096.
- 막힘: `install.sh`를 /tmp로 복사해 실행하니 `dirname $0` 때문에 YAML 적용이 빠짐 → 저장소 경로에서 직접 실행. 새 모니터 직후 규칙이 잠깐 pending(첫 평가 시 지표 없음)이었다 사라짐.

**기록 체계**
- ADR 9장, 작업 일지(이 문서) 작성. git 초기화 예정.

---

## 운영 방식 메모
- 설계·판단은 Opus, 정해진 설치·실행은 Sonnet 하위 에이전트, 스크린샷·확인은 Haiku로 나눠 토큰 절약.
- 프로젝트 상태는 `CLAUDE.md`에 유지해 새 세션·에이전트가 처음부터 다시 파악하지 않게 함.
