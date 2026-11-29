# 개발 환경 설정 가이드 (WSL2 + Docker + kind)

혼자 처음부터 따라 할 수 있게 정리한 순서입니다. 각 단계는 **어디서 실행하나 → 명령어 → 무엇을 하나 → 확인 방법** 순서입니다.

- 기준일: 2026-11-29
- 환경: Windows 11 (Hyper-V VM), WSL2 `Ubuntu-24.04`, 사용자 `sun`
- 결과: kind 클러스터 `mts-guardian` (노드 3개) + 로컬 레지스트리 `localhost:5001`

> **표기:** `PowerShell`은 Windows 터미널, `WSL`은 Ubuntu 터미널(`wsl -d Ubuntu-24.04`로 진입)에서 실행합니다.

---

## 0. 전체 구조 한눈에

```
Windows 11
└─ WSL2 (Ubuntu-24.04)
   └─ Docker
      ├─ kind 노드 컨테이너 3개  → 쿠버네티스 클러스터 "mts-guardian"
      │    ├─ mts-guardian-control-plane
      │    ├─ mts-guardian-worker
      │    └─ mts-guardian-worker2
      └─ kind-registry 컨테이너  → 로컬 이미지 저장소 (localhost:5001)
```

kind는 **쿠버네티스 노드를 Docker 컨테이너로 띄우는 도구**입니다. 그래서 WSL 하나로도 멀티 노드 클러스터를 만들 수 있습니다.

---

## 1. WSL 상태 확인

**PowerShell**
```powershell
wsl -l -v
```
- 설치된 리눅스 배포판과 WSL 버전을 보여줍니다.
- 확인: `Ubuntu-24.04`의 VERSION이 **2**여야 합니다. (1이면 Docker/kind가 안 됩니다)

**WSL 들어가기**
```powershell
wsl -d Ubuntu-24.04
```

**WSL 자원 확인** (WSL)
```bash
nproc          # CPU 개수 (현재 16)
free -g        # 메모리 (현재 31GB)
df -h /        # 디스크 여유
```

---

## 2. 필요한 도구 확인

**WSL**
```bash
which docker kind kubectl
kind version
docker version
```
- `docker`: 컨테이너 실행 엔진
- `kind`: 쿠버네티스 클러스터 생성 도구
- `kubectl`: 쿠버네티스에 명령을 내리는 도구
- 없는 것이 있으면 아래 3~4단계에서 설치합니다.

---

## 3. kubectl 설치 (sudo 없이)

**WSL**
```bash
mkdir -p ~/.local/bin
cd ~/.local/bin

# 1) 최신 안정 버전 번호 가져오기
V=$(curl -fsSL https://dl.k8s.io/release/stable.txt)
echo $V

# 2) 바이너리 다운로드
curl -fsSLo kubectl "https://dl.k8s.io/release/${V}/bin/linux/amd64/kubectl"

# 3) 체크섬 검증 (다운로드한 파일이 변조되지 않았는지 확인)
echo "$(curl -fsSL "https://dl.k8s.io/release/${V}/bin/linux/amd64/kubectl.sha256")  kubectl" | sha256sum -c

# 4) 실행 권한 부여
chmod +x kubectl

# 5) PATH에 추가 (한 번만)
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```
- 확인: `kubectl version --client` → `Client Version: v1.37.x`
- 체크섬 단계에서 `kubectl: OK`가 나와야 합니다.
- `~/.local/bin`은 내 계정 전용 폴더라 sudo가 필요 없습니다.

---

## 4. Docker 권한 주기

**문제:** `permission denied while trying to connect to the docker API at unix:///var/run/docker.sock`

Docker는 `/var/run/docker.sock`으로 통신하는데, 이 파일은 `root`와 `docker` 그룹만 쓸 수 있습니다.

**WSL**
```bash
sudo usermod -aG docker $USER
```
- `usermod -aG docker`: 내 계정을 docker 그룹에 **추가**(`-a`는 기존 그룹 유지, 꼭 붙일 것)
- sudo 비밀번호를 묻습니다.

**PowerShell** (그룹 변경은 다시 로그인해야 적용됨)
```powershell
wsl --shutdown
```

**확인** (WSL 다시 들어가서)
```bash
id -nG          # 목록에 docker가 있어야 함
docker ps       # 에러 없이 표가 나오면 성공
```

> **보안 메모:** docker 그룹은 사실상 root 권한입니다. 개인 개발 환경에서만 이렇게 하고, 공용 서버에서는 rootless Docker나 Podman을, 클러스터 안 빌드는 Kaniko를 씁니다.

---

## 5. kind 클러스터 + 로컬 레지스트리 만들기

### 5-1. 클러스터 설정 파일
[`deploy/kind/cluster.yaml`](../deploy/kind/cluster.yaml)
```yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: mts-guardian
containerdConfigPatches:          # 노드가 로컬 레지스트리를 찾을 수 있게 설정 경로 지정
  - |-
    [plugins."io.containerd.grpc.v1.cri".registry]
      config_path = "/etc/containerd/certs.d"
nodes:
  - role: control-plane
    extraPortMappings:            # Windows/WSL에서 접속할 포트
      - { containerPort: 30080, hostPort: 8080 }   # frontend
      - { containerPort: 30081, hostPort: 8081 }   # backend API
  - role: worker
  - role: worker
```

### 5-2. 한 번에 만들기 (스크립트)
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/kind/up.sh    # Windows 줄바꿈(CRLF) 제거, 처음 한 번만
bash deploy/kind/up.sh
```
[`deploy/kind/up.sh`](../deploy/kind/up.sh)가 하는 일 (여러 번 실행해도 안전함):

| 순서 | 동작 | 이유 |
|---|---|---|
| 1 | `registry:2` 컨테이너를 `localhost:5001`로 실행 | 내가 만든 이미지를 저장할 곳 |
| 2 | `kind create cluster --config cluster.yaml` | 노드 3개 클러스터 생성 (이미 있으면 건너뜀) |
| 3 | 각 노드에 `hosts.toml` 작성 | 노드가 `localhost:5001`을 레지스트리 컨테이너로 연결 |
| 4 | `docker network connect kind kind-registry` | 레지스트리를 kind 네트워크에 연결 |
| 5 | `local-registry-hosting` ConfigMap 생성 | 다른 도구가 레지스트리 주소를 알 수 있게 표준 방식으로 공개 |

### 5-3. 직접 하나씩 해 보고 싶다면
```bash
# 1) 레지스트리
docker run -d --restart=always -p 127.0.0.1:5001:5000 --network bridge --name kind-registry registry:2

# 2) 클러스터
kind create cluster --config deploy/kind/cluster.yaml

# 3) 노드마다 레지스트리 연결 설정
for node in $(kind get nodes --name mts-guardian); do
  docker exec "$node" mkdir -p /etc/containerd/certs.d/localhost:5001
  printf '[host."http://kind-registry:5000"]\n' | docker exec -i "$node" cp /dev/stdin /etc/containerd/certs.d/localhost:5001/hosts.toml
done

# 4) 네트워크 연결
docker network connect kind kind-registry
```

---

## 6. 동작 확인

**WSL**
```bash
# 노드 3개가 Ready가 될 때까지 대기
kubectl wait --for=condition=Ready nodes --all --timeout=180s
kubectl get nodes

# 레지스트리 왕복 테스트: 이미지 올리고 → 클러스터에서 받아 실행
docker pull busybox:1.36
docker tag busybox:1.36 localhost:5001/busybox:1.36
docker push localhost:5001/busybox:1.36
kubectl run regtest --image=localhost:5001/busybox:1.36 --restart=Never -- echo REGISTRY_OK
kubectl wait --for=jsonpath='{.status.phase}'=Succeeded pod/regtest --timeout=120s
kubectl logs regtest          # REGISTRY_OK 가 나오면 성공
kubectl delete pod regtest
```

기대 결과:
```
NAME                         STATUS   ROLES           VERSION
mts-guardian-control-plane   Ready    control-plane   v1.35.0
mts-guardian-worker          Ready    <none>          v1.35.0
mts-guardian-worker2         Ready    <none>          v1.35.0
```

---

## 7. 자주 쓰는 명령

| 목적 | 명령 (WSL) |
|---|---|
| 클러스터 목록 | `kind get clusters` |
| 현재 연결된 클러스터 | `kubectl config current-context` (→ `kind-mts-guardian`) |
| 클러스터 전환 | `kubectl config use-context kind-mts-guardian` |
| 모든 파드 보기 | `kubectl get pods -A` |
| 노드 컨테이너 보기 | `docker ps` |
| 로컬 이미지를 클러스터에 직접 넣기 (레지스트리 없이) | `kind load docker-image <이미지> --name mts-guardian` |
| 클러스터 삭제 | `kind delete cluster --name mts-guardian` |
| 다시 만들기 | `bash deploy/kind/up.sh` |

> PC를 재시작해도 클러스터는 Docker 컨테이너라 Docker가 다시 뜨면 같이 살아납니다. 이상하면 삭제 후 `up.sh`로 다시 만드는 게 가장 빠릅니다.

---

## 8. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `permission denied ... docker.sock` | docker 그룹 아님 | 4단계 후 `wsl --shutdown` |
| `$'\r': command not found` | Windows에서 만든 스크립트의 CRLF 줄바꿈 | `sed -i 's/\r$//' 파일.sh` |
| PowerShell에서 `wsl -- bash -lc "..."` 가 이상하게 깨짐 | PowerShell이 `$`, 따옴표를 먼저 해석 | 명령을 `.sh` 파일로 저장하고 `wsl -d Ubuntu-24.04 -- bash /mnt/c/경로/파일.sh`로 실행 |
| `kubectl: command not found` | PATH 미적용 | `source ~/.bashrc` 또는 새 터미널 |
| 노드가 계속 `NotReady` | CNI(네트워크) 준비 중 | 1분 정도 기다린 뒤 `kubectl get pods -n kube-system` 확인 |
| 파드가 `ImagePullBackOff` (localhost:5001 이미지) | 레지스트리 연결 설정 누락 | `up.sh` 다시 실행 (3~4번 단계 재적용) |
| 포트 8080/8081 충돌 | 다른 프로그램이 사용 중 | `cluster.yaml`의 `hostPort` 변경 후 클러스터 재생성 |
| kube-proxy `too many open files` | inotify 한도 부족 | 9-1 |
| 노드 컨테이너 `Exited (128)` | WSL 유휴 종료 | 9-2, `deploy/kind/start.sh` |
| 재시작 직후 `Forbidden ... clusterrole not found` | API 서버가 아직 기동 중 | 30초 정도 기다렸다 다시 실행 |
| `python3 -m venv` 실패 | `python3-venv` 미설치 | `sudo apt install python3.12-venv` 또는 10-3처럼 컨테이너에서 실행 |

---

## 9. WSL 안정화 (꼭 할 것)

### 9-1. inotify 한도 올리기
**증상:** 재시작 후 kube-proxy가 `too many open files`로 죽음 → 파드 안에서 `nc: bad address 'mysql'`, `10.96.0.1:443 i/o timeout` (DNS·서비스 IP 불통)

**원인:** 노드 컨테이너마다 파일 감시(inotify)를 많이 쓰는데 WSL 기본 `max_user_instances=128`이 모자람. kind 권장값은 512.

**WSL** (영구 적용)
```bash
echo -e "fs.inotify.max_user_instances=512\nfs.inotify.max_user_watches=524288" | sudo tee /etc/sysctl.d/99-kind.conf
sudo sysctl --system
sysctl fs.inotify.max_user_instances    # 512 확인
```
이미 망가진 상태라면 네트워크 파드를 재시작:
```bash
kubectl delete pod -n kube-system -l k8s-app=kube-proxy
kubectl rollout restart deploy -n kube-system coredns
```

### 9-2. WSL 유휴 종료
**증상:** 명령 하나 끝나고 잠시 뒤 `docker ps -a`에 kind 노드가 `Exited (128)`.

**원인:** 실행 중인 프로세스가 없으면 WSL VM이 스스로 꺼짐 → 노드 컨테이너도 같이 꺼짐.

**대응:** 작업하는 동안 WSL 터미널 하나를 열어 두거나, `kubectl port-forward`(아래 10-2)처럼 계속 도는 프로세스를 띄워 둔다. 꺼졌으면:
```bash
bash deploy/kind/start.sh    # 레지스트리 + 노드 재시작 후 Ready 대기
```

---

## 10. Kubeflow Pipelines (KFP) 설치

### 10-1. 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/kfp/*.sh
bash deploy/kfp/install.sh     # KFP 2.18.2, platform-agnostic
bash deploy/kfp/wait.sh        # 모든 Deployment Available 대기 (수 분)
```
[`install.sh`](../deploy/kfp/install.sh)가 하는 일:

| 순서 | 명령 | 설명 |
|---|---|---|
| 1 | `kubectl apply -k .../cluster-scoped-resources?ref=2.18.2` | CRD(Argo Workflow 등)와 `kubeflow` 네임스페이스 |
| 2 | `kubectl wait ... crd/applications.app.k8s.io` | CRD 등록 완료 대기 |
| 3 | `kubectl apply -k .../env/platform-agnostic?ref=2.18.2` | KFP 본체: API 서버, UI, MySQL, SeaweedFS(오브젝트 저장소), Argo 컨트롤러 |

- **"단독(standalone)" 설치:** Kubeflow 전체(대시보드, 노트북, 인증) 없이 파이프라인 기능만 설치. 가볍고 kind에서 안정적이다.
- 확인: `kubectl get pods -n kubeflow` → 모두 `Running` (signing-key-init 1개는 `Completed`가 정상)

### 10-2. UI 열기
**WSL** (터미널 하나를 이 용도로 열어 둠)
```bash
bash deploy/kfp/ui.sh          # http://localhost:8090
```
- 8080/8081은 kind 포트 매핑이 쓰므로 8090을 사용.
- Windows 브라우저에서 `http://localhost:8090` 접속 (WSL localhost는 Windows로 자동 전달됨).

### 10-3. 데모 파이프라인 실행
WSL에 `python3-venv`가 없어 가상환경을 못 만드는 경우가 있어서, **컨테이너 안에서 KFP SDK를 실행**한다 (호스트에 아무것도 설치하지 않음).

**WSL** (UI 포트포워딩이 켜져 있어야 함)
```bash
bash ml/run_in_docker.sh ml/pipelines/demo_detection.py
```
- [`demo_detection.py`](../ml/pipelines/demo_detection.py): `generate_telemetry`(장애 구간을 심은 1분 단위 합성 신호) → `train_detector`(Isolation Forest) → `evaluate`(recall, precision, 탐지 지연)
- 각 단계는 `python:3.12-slim` 파드에서 실행되고, 결과물은 SeaweedFS에 저장된다.
- 기대 출력: `state SUCCEEDED` (첫 실행은 이미지·패키지 다운로드로 3분 정도)

### 10-4. 포트폴리오 스크린샷
**WSL**
```bash
bash docs/capture/capture.sh <run_id>
```
- Playwright 컨테이너가 1440×900 @2x PNG를 `docs/images/`에 저장
- `kfp_01_run_graph` (DAG), `kfp_02_run_metrics` (지표), `kfp_03_runs_list`, `kfp_04_pipelines`

---

## 11. Kafka (Strimzi) 설치

> **Helm vs 오퍼레이터:** Helm은 YAML 묶음(차트)을 설치하는 패키지 매니저이고, 오퍼레이터(Strimzi)는 클러스터 안에서 `Kafka` 같은 커스텀 리소스를 감시하며 브로커 파드·볼륨·인증서·롤링 업데이트를 대신 관리하는 프로그램입니다. 여기서는 Helm으로 **오퍼레이터만** 설치하고, Kafka 자체는 오퍼레이터에게 YAML로 주문합니다.

- 버전: Strimzi **1.3.1** (2026-11-04 릴리스), Kafka **4.3.2** (이 릴리스의 기본/최신 지원 버전), KRaft 모드(ZooKeeper 없음)
- 결과: 네임스페이스 `kafka`, 클러스터 `mts-kafka`, 브로커 겸 컨트롤러 3대

### 11-1. Helm 설치
**WSL** (이미 설치됨: `~/.local/bin/helm` v4.3.2, sha256 검증 완료)
```bash
bash deploy/tools/install_helm.sh     # 없을 때만
helm version --short
```
- [`install_helm.sh`](../deploy/tools/install_helm.sh): sudo 없이 `~/.local/bin`에 받고 체크섬을 검증합니다.

### 11-2. 오퍼레이터 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/kafka/*.sh
bash deploy/kafka/install.sh
```
- [`install.sh`](../deploy/kafka/install.sh): `kafka` 네임스페이스 생성 → `helm upgrade --install strimzi oci://quay.io/strimzi-helm/strimzi-kafka-operator --version 1.3.1` (OCI 실패 시 `https://strimzi.io/charts/`로 재시도) → 오퍼레이터 Deployment가 Available 될 때까지 대기. 여러 번 실행해도 안전합니다.
- 확인: `kubectl -n kafka get deploy strimzi-cluster-operator`

### 11-3. Kafka 클러스터 + 토픽
**WSL**
```bash
kubectl -n kafka apply -f deploy/kafka/kafka-cluster.yaml
kubectl -n kafka wait kafka/mts-kafka --for=condition=Ready --timeout=600s   # 약 1~2분
kubectl -n kafka apply -f deploy/kafka/topics.yaml
kubectl -n kafka get kafkatopic
```
- [`kafka-cluster.yaml`](../deploy/kafka/kafka-cluster.yaml): 노드 풀 `dual-role`(controller+broker 겸용 3대, 각 5Gi `standard` PVC, 요청 512Mi/250m, 상한 1Gi) + `Kafka mts-kafka`(내부 plain 9092 / tls 9093, 복제 3, `min.insync.replicas` 2, 토픽·유저 오퍼레이터)
- Strimzi 1.x는 API `kafka.strimzi.io/v1`이고 KRaft·노드 풀이 기본이라 예전의 `strimzi.io/node-pools`, `strimzi.io/kraft` 어노테이션이 **필요 없습니다.**
- [`topics.yaml`](../deploy/kafka/topics.yaml): `app-telemetry`(파티션 6, 보관 7일), `order-attempts`(3), `incident-events`(3), 모두 복제 3
- 접속 주소(클러스터 안): `mts-kafka-kafka-bootstrap.kafka.svc:9092`

### 11-4. 송수신 검증
**WSL**
```bash
bash deploy/kafka/verify.sh
```
- [`verify.sh`](../deploy/kafka/verify.sh): 임시 파드로 `incident-events`에 메시지 3개 생산 → `--from-beginning --max-messages 3`으로 소비 → 파드 자동 삭제. 기대 출력: `verify-1..3` 과 `OK: 송수신 확인`
- 주의: 테스트 메시지가 `incident-events`에 남습니다. 다른 토픽은 `TOPIC=order-attempts bash deploy/kafka/verify.sh`.

### 11-5. 리소스 설명

| 리소스 | 종류 | 역할 |
|---|---|---|
| `strimzi-cluster-operator` | Deployment | Kafka CR을 감시하고 클러스터를 만들고 관리 |
| `dual-role` | KafkaNodePool | 브로커+컨트롤러 겸용 파드 3대와 PVC 정의 |
| `mts-kafka` | Kafka | 클러스터 본체 설정(버전, 리스너, 복제 설정) |
| `mts-kafka-dual-role-0/1/2` | Pod | 실제 Kafka 노드 |
| `mts-kafka-entity-operator` | Deployment | 토픽 오퍼레이터 + 유저 오퍼레이터 |
| `mts-kafka-kafka-bootstrap` | Service | 앱이 접속하는 주소 (9092 plain, 9093 tls) |
| `app-telemetry` 등 | KafkaTopic | YAML로 선언하는 토픽 (오퍼레이터가 실제 토픽 생성) |

### 11-6. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| 노드 풀에 `strimzi.io/node-pools` 어노테이션을 붙이라는 옛 예제 | Strimzi 1.x는 불필요 | 어노테이션 없이 `kafka.strimzi.io/v1` 사용 |
| `kafka-producer` 파드 이름이 이미 존재 | 이전 검증이 중간에 끊김 | `kubectl -n kafka delete pod kafka-producer kafka-consumer` (verify.sh는 시작 시 자동 정리) |
| `.sh` 안 한글이 `?`로 깨짐 | PowerShell `Set-Content -Encoding ascii`로 저장 | UTF-8로 저장 (에디터/Write 도구 사용) |
| 파드가 `Pending` | 노드 정지 또는 PVC 미바인딩 | `bash deploy/kind/start.sh`, `kubectl -n kafka get pvc` |
| 클러스터 삭제 후 재생성 시 옛 데이터 | `deleteClaim: false`라 PVC 유지 | `kubectl -n kafka delete pvc -l strimzi.io/cluster=mts-kafka` |

---

## 12. Airflow 설치

- 버전: Helm 차트 `apache-airflow/airflow` **1.22.0** (Airflow **3.2.2**), KubernetesExecutor (태스크마다 파드 하나가 떴다 사라짐)
- 결과: 네임스페이스 `airflow`, 이미지 `localhost:5001/mts-airflow:<날짜-시각>`, UI `http://localhost:8091`
- **역할 분담:** Airflow = 언제/무엇을 트리거할지(스케줄·의존성), KFP = ML 파이프라인 실제 실행.
- **왜 커스텀 이미지인가:** DAG를 이미지에 굽습니다. gitSync는 아직 git 원격 저장소가 없어 쓸 수 없고, hostPath는 kind에서 `extraMounts`를 넣어 클러스터를 다시 만들어야 합니다. 이미지 방식은 `localhost:5001`만 있으면 되고 운영 환경(Hyper-V VM)에서도 그대로 통합니다. DAG를 고치면 이미지를 다시 빌드해 `install.sh`를 다시 실행합니다.

### 12-1. 설치 (빌드 → 푸시 → helm)
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/airflow/*.sh
bash deploy/airflow/install.sh      # 약 3~5분, 여러 번 실행해도 안전
```
- [`build.sh`](../deploy/airflow/build.sh): `~/venvs/kfp`로 `ml/pipelines/demo_detection.py`를 YAML로 컴파일 → [`airflow/Dockerfile`](../airflow/Dockerfile)로 이미지 빌드(DAG + 컴파일된 파이프라인 + `kfp==2.18.2`) → `localhost:5001/mts-airflow:<태그>` 푸시, 마지막 줄에 태그 출력
- [`values-kind.yaml`](../deploy/airflow/values-kind.yaml): KubernetesExecutor, 내장 PostgreSQL(2Gi), redis·flower·statsd·triggerer 끔, 파드별 낮은 리소스 요청(scheduler 200m/512Mi, api-server 200m/768Mi, dag-processor 200m/512Mi, postgres 100m/256Mi, 태스크 파드 100m/384Mi)
- [`install.sh`](../deploy/airflow/install.sh): 네임스페이스 생성 → 차트 저장소 추가 → `build.sh` → `helm upgrade --install ... --timeout 20m --wait`
- 확인: `kubectl -n airflow get pods` → api-server, dag-processor, scheduler, postgresql `Running` (migrations·create-user는 `Completed`)

### 12-2. UI 열기
**WSL**
```bash
bash deploy/airflow/ui.sh          # 백그라운드 포트포워딩, PID는 /tmp/airflow-ui.pid
```
- `http://localhost:8091` — 로그인 `admin` / `admin` (**개발 전용**, 운영에서는 비밀번호를 Secret으로 바꿀 것)
- 중지: `kill $(cat /tmp/airflow-ui.pid)`
- 확인: `curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8091/` → `200`

### 12-3. 샘플 DAG 실행
| DAG | 하는 일 |
|---|---|
| `market_data_daily` | 평일 16:00(KST). 합성 주문/텔레메트리 샘플 → 하루 요약(JSON, XCom). 실제 시세 수집(pykrx)은 TODO |
| `trigger_kfp_retrain` | 수동 실행. `ml-pipeline.kubeflow.svc.cluster.local:8888`에 데모 파이프라인 제출 후 완료까지 대기 (실험 `mts-guardian-demo`) |

**WSL** (UI에서 토글/Trigger 버튼으로도 됩니다)
```bash
S=$(kubectl -n airflow get pod -l component=scheduler -o name | head -1)
kubectl -n airflow exec $S -c scheduler -- airflow dags unpause market_data_daily
kubectl -n airflow exec $S -c scheduler -- airflow dags trigger market_data_daily
kubectl -n airflow exec $S -c scheduler -- airflow dags trigger trigger_kfp_retrain
kubectl -n airflow exec $S -c scheduler -- airflow dags list-runs trigger_kfp_retrain -o plain
```
- 기대: 두 DAG 모두 `success`. KFP UI(`http://localhost:8090`)에 실행 `airflow-retrain`이 `SUCCEEDED`로 보입니다.
- airflow 네임스페이스의 파드는 `kubeflow` 서비스에 별도 설정 없이 접근됩니다 (NetworkPolicy 없음).
- **파이프라인을 바꾸면 Airflow 이미지를 다시 빌드해야 한다** (`bash deploy/airflow/install.sh`). `build.sh`가 매번 `ml/pipelines/demo_detection.py`를 새로 컴파일해 이미지에 굽기 때문입니다.
- **end-to-end 흐름:** Airflow `trigger_kfp_retrain` → KFP 파이프라인(generate → train → evaluate → promote) → MLflow 모델 `incident-detector` 새 버전 등록 + recall이 `min_recall` 이상이면 alias `staging`/`production` 갱신. DAG 파라미터 `mlflow_uri`(기본 `http://mlflow.mlflow.svc.cluster.local:5000`)·`min_recall`(기본 0.5)는 Trigger 시 바꿀 수 있고, 새 버전이 매번 등록되도록 KFP 캐시는 끈다(`enable_caching=False`).
- `helm upgrade`가 `field is immutable`(airflow-create-user / airflow-run-airflow-migrations Job)로 실패하면 `kubectl -n airflow delete job airflow-create-user airflow-run-airflow-migrations` 후 `install.sh`를 다시 실행합니다.

### 12-4. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| 파드가 `Init:Error`, 로그에 `cannot import name '_ExtendedAttributes' from 'opentelemetry.util.types'` | `pip install kfp`가 Airflow가 쓰는 opentelemetry-api·kubernetes·oauthlib 버전을 바꿈 | Dockerfile에서 설치 후 이 셋을 Airflow 공식 constraints 버전으로 되돌림 (kfp는 `kubernetes<31`을 요구하지만 클라이언트 호출엔 무관) |
| 모든 파드가 `wait-for-airflow-migrations`에서 `unapplied migrations after 60 seconds` | `helm --wait`는 post-install 훅(마이그레이션 Job)을 파드가 Ready 되기 전엔 실행하지 않아 교착 | `values-kind.yaml`에서 `migrateDatabaseJob.useHelmHooks: false`, `createUserJob.useHelmHooks: false` |
| 이미지에 `--constraint` 적용 시 `ResolutionImpossible` | Airflow constraints가 kfp 요구 버전(google-api-core, kubernetes)을 고정 | 위처럼 constraints는 설치 후 일부만 되돌리는 방식으로 사용 |
| 완료된 태스크의 로그가 UI에 안 보임 | KubernetesExecutor 태스크 파드는 끝나면 삭제됨 (로그 볼륨 없음) | 개발 중엔 XCom/KFP UI로 확인. 필요하면 `logs.persistence`(RWX 스토리지) 또는 원격 로깅 추가 |
| DAG 수정이 반영 안 됨 | DAG가 이미지에 구워져 있음 | `bash deploy/airflow/install.sh` 다시 실행 |

---

## 13. MLflow 설치

- 버전: MLflow **3.18.0** (공식 이미지 `ghcr.io/mlflow/mlflow:v3.18.0` + `psycopg2-binary`), 네임스페이스 `mlflow`
- 서비스: 클러스터 안 `http://mlflow.mlflow.svc.cluster.local:5000`, UI(포트포워딩) `http://localhost:8092`
- **구성과 이유**
  - **백엔드 저장소 = 공식 `postgres:17`** (StatefulSet + PVC). 실험·run·모델 레지스트리 메타데이터가 여기 들어갑니다. SQLite는 동시 쓰기에 약해 쓰지 않습니다.
  - **아티팩트 = 프록시 방식 (`--serve-artifacts --artifacts-destination /mlflow/artifacts`, PVC 5Gi).** 클라이언트(KFP 파드 등)는 S3 자격증명 없이 MLflow 서버 HTTP로 올리고, 서버가 PVC에 저장합니다. 운영에서는 S3 호환 스토리지(MinIO/Ceph/클라우드)를 `--artifacts-destination`에 지정하면 클라이언트 변경 없이 바뀝니다. (Bitnami 이미지는 2025년 유료화, MinIO 커뮤니티 이미지는 중단되어 쓰지 않았습니다.)
  - **차트 = 직접 만든 작은 차트** [`deploy/helm/mlflow/`](../deploy/helm/mlflow/) (Deployment, Service, PVC, Postgres StatefulSet, Secret). 필요한 설정이 몇 개뿐이고 공식 postgres 이미지·프록시 아티팩트·non-root를 그대로 쓰기 위해 community 차트보다 단순했습니다.
  - non-root: MLflow uid 1000, Postgres는 공식 이미지 기본 uid 999.
  - MLflow 3 보안 미들웨어(Host 검사): `--allowed-hosts`에 서비스 DNS 변형들과 `localhost:*`, `127.0.0.1:*`를 넣어 클러스터 안/포트포워드 둘 다 동작합니다 (`values.yaml`의 `allowedHosts`).
  - 리소스 요청: mlflow 100m/256Mi (limit 1Gi), postgres 50m/128Mi (limit 512Mi).

### 13-1. 빌드 + 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/mlflow/*.sh
bash deploy/mlflow/install.sh      # 이미지 빌드/푸시 → helm upgrade --install → Ready 대기, 여러 번 실행해도 안전
```
- [`Dockerfile`](../deploy/mlflow/Dockerfile): 공식 이미지 + `psycopg2-binary`(공식 이미지엔 PostgreSQL 드라이버가 없음) + uid 1000 사용자
- [`build.sh`](../deploy/mlflow/build.sh): `localhost:5001/mts-mlflow:3.18.0-1` 빌드·푸시, 마지막 줄에 태그 출력
- 확인: `kubectl -n mlflow get pods` → `mlflow-...` 와 `mlflow-postgres-0` 모두 `1/1 Running`

### 13-2. UI 열기
**WSL**
```bash
bash deploy/mlflow/ui.sh           # 백그라운드 포트포워딩 8092, PID는 /tmp/mlflow-ui.pid
```
- `http://localhost:8092` (로그인 없음 — 개발 전용)
- 중지: `kill $(cat /tmp/mlflow-ui.pid); rm /tmp/mlflow-ui.pid`
- 확인: `curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8092/` → `200`, `curl -s -X POST -H 'Content-Type: application/json' -d '{}' http://localhost:8092/api/2.0/mlflow/experiments/search` → 실험 목록 JSON

### 13-3. KFP 파이프라인에서 기록하기
[`ml/pipelines/demo_detection.py`](../ml/pipelines/demo_detection.py)가 다음을 합니다 (실험 `mts-detection`).

| 단계 | MLflow에 하는 일 |
|---|---|
| `train_detector` | params(algorithm, contamination, rows) 기록, sklearn 모델 로깅 + `incident-detector`로 등록, 새 버전에 alias **`staging`** |
| `evaluate` | 같은 run에 metrics(recall, precision, mttd_minutes) 기록 |
| `promote` | `recall >= min_recall`(파이프라인 파라미터, 기본 0.5)이면 같은 버전에 alias **`production`** |

**WSL** (KFP 포트포워딩 8090이 떠 있어야 함: `bash deploy/kfp/ui.sh`)
```bash
bash ml/run_in_docker.sh ml/pipelines/demo_detection.py     # 약 4~6분
```
- 파이프라인 파라미터 `mlflow_uri`(기본 서비스 DNS), `min_recall`로 서버 주소·기준을 바꿉니다. 컴포넌트에는 서버와 같은 버전의 `mlflow-skinny==3.18.0`을 설치합니다 (sklearn 로깅과 레지스트리에 충분).
- 확인: KFP 실행 `SUCCEEDED`, MLflow UI → Experiments `mts-detection`에 run(metrics 포함), Models → `incident-detector` 버전 1에 `staging`, `production`.
- **alias 사용법:** alias는 "이름표"로, 버전 하나를 가리킵니다 (여러 alias가 같은 버전을 가리켜도 됨). 서빙은 버전 번호 대신 `models:/incident-detector@production`으로 로드합니다. **롤백 = `production` alias를 이전 버전으로 옮기기:**
  ```python
  from mlflow import MlflowClient
  MlflowClient("http://localhost:8092").set_registered_model_alias("incident-detector", "production", "1")
  ```
- 참고: Airflow 이미지에 구워진 컴파일된 파이프라인(YAML)은 옛 버전(MLflow 없음)입니다. `trigger_kfp_retrain`은 `deploy/airflow/install.sh`로 이미지를 다시 빌드할 때까지 옛 파이프라인을 씁니다.

### 13-4. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| mlflow 파드가 기동 10초 안에 `OOMKilled` 반복 (limit 2Gi도 초과) | MLflow 3 서버가 잡 러너(huey 컨슈머 프로세스 8개, 각 ~240MB)를 함께 띄움 | 환경변수 `MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false` (차트에 반영, 이후 약 570MB), workers=2 |
| `helm upgrade`가 `another operation (install/upgrade/rollback) is in progress` | 앞선 `--wait` 설치를 중간에 끊어 릴리스가 pending 상태로 남음 | `helm -n mlflow uninstall mlflow` 후 `install.sh` 다시 (PVC는 유지됨) |
| KFP `train_detector` 실패: `No module named 'skops'` | MLflow 3의 sklearn 기본 직렬화(skops)가 추가 패키지 필요 | `log_model(..., serialization_format="cloudpickle")` |
| KFP 컴파일 오류 `The task has multiple outputs` | `evaluate`가 Metrics 출력과 반환값을 모두 가짐 | `ev.outputs["Output"]`로 참조 |
| 실패한 run(`FAILED`)이 UI에 남음 | 위 skops 오류 때 만들어진 run | UI에서 삭제해도 되고 그냥 둬도 무방 |

---

## 14. KServe 설치

- 버전: KServe **v0.21.0** (2026-11 기준 최신 stable), cert-manager **v1.21.3**, 모두 Helm
- 네임스페이스: `cert-manager`, `kserve`(컨트롤러), `serving`(우리 모델)
- **RawDeployment(Standard) 모드를 고른 이유:** Serverless 모드는 Knative Serving + Istio(또는 Kourier)가 필요해 kind에 올리기엔 무겁습니다. Raw 모드는 InferenceService 하나가 일반 `Deployment` + `Service`(+선택적 HPA)가 될 뿐이라 가볍고 디버깅이 쉽습니다. 대신 **canary 트래픽 분할(`canaryTrafficPercent`)과 scale-to-zero는 못 씁니다** (Knative 기능). 인그레스 컨트롤러도 없으므로 `disableIngressCreation=true`로 인그레스 생성을 끄고, 클러스터 안은 서비스 DNS, 밖은 포트포워딩으로 호출합니다.
- **cert-manager가 필요한 이유:** KServe 컨트롤러의 웹훅(ISVC 검증·파드 변형) 인증서를 cert-manager가 발급합니다. 먼저 설치되어 있어야 합니다.
- **설치 방법:** 공식 문서의 Helm 설치 — 차트 `kserve-crd`(CRD)와 `kserve-resources`(컨트롤러). (참고: 예전 `kserve` 차트 이름은 v0.21.0에 없고 `kserve-resources`입니다.) 차트 기본값이 `Knative`라서 `--set kserve.controller.deploymentMode=RawDeployment`를 명시합니다.
- **서빙 방식 = 커스텀 predictor:** 모델 파일을 스토리지에서 받는 대신, 직접 만든 이미지가 시작할 때 MLflow 레지스트리의 `models:/incident-detector@production`을 HTTP로 내려받습니다 (프록시 아티팩트라 S3 자격증명 불필요). 코드는 [`serving/predictor/`](../serving/predictor/) (`app.py`, `Dockerfile`, `requirements.txt`), 배포 매니페스트와 스크립트는 [`deploy/kserve/`](../deploy/kserve/)에 둡니다.

### 14-1. 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/kserve/*.sh
bash deploy/kserve/install.sh      # cert-manager → kserve-crd → kserve-resources (Raw 모드), 여러 번 실행해도 안전
```
- 확인: `kubectl get pods -n cert-manager` 3개, `kubectl -n kserve get pods` → `kserve-controller-manager 2/2 Running`

### 14-2. predictor 이미지 빌드 + 배포
**WSL**
```bash
bash deploy/kserve/build.sh                       # localhost:5001/mts-detector:0.1.0 빌드·푸시
kubectl apply -f deploy/kserve/isvc.yaml          # ns serving + InferenceService incident-detector
kubectl -n serving wait isvc/incident-detector --for=condition=Ready --timeout=300s
```
- 이미지: `python:3.12-slim` + `kserve==0.21.0`, `mlflow-skinny==3.18.0`(서버와 동일), `scikit-learn==1.5.2`/`numpy`/`pandas`(학습 컴포넌트와 동일 버전 → pickle 호환). uid 1000 non-root.
- `app.py`: `load()`에서 `MLFLOW_TRACKING_URI`로 접속 → alias를 버전 번호로 풀고 `mlflow.sklearn.load_model`로 로드(IsolationForest의 `score_samples`를 쓰려면 pyfunc이 아니라 sklearn flavor가 필요) → 버전을 로그와 응답에 남깁니다. 특성 순서는 학습과 같은 `requests, error_rate, p95_ms`.
- 리소스: predictor 요청 100m / 384Mi (limit 메모리 1Gi), 컨트롤러 100m / 300Mi(+rbac-proxy 100m/300Mi), 레플리카 1.
- 확인: `kubectl -n serving get isvc,pods` → `READY True`, `1/1 Running`. 로그에 `loaded models:/incident-detector@production -> version 3 ...`

### 14-3. 예측 호출
**클러스터 안** (임시 파드)
```bash
kubectl -n serving run curl-test --rm -i --restart=Never --image=curlimages/curl:8.11.1 --quiet -- \
  -s -X POST -H 'Content-Type: application/json' -d '{"instances":[[1000,0.01,250],[400,0.3,1800]]}' \
  http://incident-detector-predictor.serving.svc.cluster.local/v1/models/incident-detector:predict
```
**WSL → 로컬** (포트포워딩 8093)
```bash
bash deploy/kserve/ui.sh          # 백그라운드, PID는 /tmp/kserve-pf.pid
bash deploy/kserve/predict.sh     # deploy/kserve/sample.json 전송 (다른 파일: predict.sh 파일명)
```
응답 예:
```json
{"predictions":[{"anomaly_score":0.3573,"is_incident":false},{"anomaly_score":0.8438,"is_incident":true}],
 "model_name":"incident-detector","model_version":"3","model_uri":"models:/incident-detector@production"}
```
- `instances`의 각 항목은 `[requests, error_rate, p95_ms]` 리스트 또는 같은 이름의 객체. `anomaly_score`는 클수록 이상, `is_incident`는 IsolationForest의 `predict == -1`.
- 중지: `kill $(cat /tmp/kserve-pf.pid); rm /tmp/kserve-pf.pid`

### 14-4. 새 버전 반영과 롤백
Raw 모드에는 canary 분할이 없으므로 **alias 이동 + predictor 재시작**으로 전환합니다 (Deployment 롤링 업데이트라 새 파드가 Ready가 된 뒤 옛 파드가 내려갑니다). 새 모델 승격과 롤백이 같은 절차입니다.
```bash
# 1) production alias 를 원하는 버전으로 (롤백이면 이전 버전). MLflow 포트포워딩 8092 필요
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"name":"incident-detector","alias":"production","version":"1"}' \
  http://127.0.0.1:8092/api/2.0/mlflow/registered-models/alias
# 2) predictor 가 alias 를 다시 읽도록 재시작
bash deploy/kserve/restart.sh
# 3) 확인
bash deploy/kserve/predict.sh     # "model_version":"1"
```
- 실제로 해 본 결과: alias → v1 후 재시작하면 `model_version:"1"`, alias를 v3로 되돌려 재시작하면 `"3"`. (데모 모델들이 같은 합성 데이터·시드로 학습돼 점수는 같습니다. 버전 구분은 `model_version`으로 확인.)
- 포트포워딩은 옛 파드에 붙어 있으므로 재시작 뒤엔 `kill $(cat /tmp/kserve-pf.pid); rm /tmp/kserve-pf.pid; bash deploy/kserve/ui.sh`로 다시 띄웁니다.
- 한계: 버전을 정확히 고정하고 싶으면 alias 대신 `models:/incident-detector/<버전>`을 env로 주는 방법도 있습니다. 비율 기반 canary가 필요해지면 Serverless 모드(Knative)나 Gateway API/Argo Rollouts로 확장합니다.

### 14-5. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `helm show chart oci://ghcr.io/kserve/charts/kserve` → `not found` | v0.21.0에는 차트 이름이 `kserve-resources` | `kserve-crd` + `kserve-resources` 사용 |
| `kubectl rollout restart deploy/incident-detector-predictor`를 해도 새 파드가 뜨자마자 `Terminating`, 옛 파드가 그대로 | KServe 컨트롤러가 Deployment를 ISVC 기준으로 되돌림 (`restartedAt` 어노테이션 삭제) | `bash deploy/kserve/restart.sh` (ISVC `spec.predictor.annotations`에 타임스탬프를 넣어 새 revision 생성) |
| `ISVC` URL이 `http://incident-detector-serving.example.com`로 보임 | 인그레스를 끄고 기본 도메인을 그대로 둠 (외부 접근 경로가 없음) | 정상. 서비스 DNS(`incident-detector-predictor.serving.svc.cluster.local`) 또는 포트포워딩 사용 |
| 임시 curl 파드에서 `couldn't attach to pod ... falling back to streaming logs` 경고, 응답이 두 번 출력 | `--rm -i` 파드가 너무 빨리 끝나 attach 실패 후 로그로 대체 | 무시해도 됨 |
| `kubectl top` → `Metrics API not available` | kind에 metrics-server 없음 | 리소스는 요청/limit 값으로 확인 |

---
## 15. Katib 설치

- 버전: Katib **v0.19.0** (2026-11 기준 GitHub 최신 stable), 공식 문서의 **standalone** 설치(kustomize `installs/katib-standalone`)
- 네임스페이스: `kubeflow` (KFP와 같은 곳). 추가되는 것은 `katib-controller`, `katib-db-manager`, `katib-mysql`(자체 MySQL 8.0.29 + PVC `katib-mysql`), `katib-ui`뿐이고 CRD(Experiment/Trial/Suggestion)와 웹훅이 클러스터 범위로 생깁니다. KFP의 `mysql` 서비스·`mysql-pv-claim`과는 이름이 달라 충돌하지 않습니다(설치 전에 `kustomize` 결과로 확인).
- **무엇을 하나:** 하이퍼파라미터 탐색 자동화. 우리는 장애 감지기(IsolationForest)의 `n_estimators`, `contamination`, `max_samples`를 바꿔 가며 학습·평가를 반복해 F1이 가장 높은 조합을 찾습니다.
- **개념**
  - **Experiment**: 탐색 한 건의 정의 (목표 지표, 탐색 알고리즘, 파라미터 범위, 트라이얼 템플릿, 최대 횟수).
  - **Trial**: 파라미터 한 조합으로 도는 학습 한 번. 템플릿의 `Job`이 파드로 실행됩니다.
  - **Suggestion**: 알고리즘(random, tpe, bayesian 등)을 돌리는 파드 `<experiment>-random-...`. 다음에 시도할 파라미터를 컨트롤러에 알려 줍니다. 처음 만들 때 알고리즘 이미지를 받느라 1분쯤 걸립니다.
- **지표 수집(StdOut):** 컨트롤러가 트라이얼 파드에 메트릭 수집 사이드카를 주입해 컨테이너 표준출력에서 `이름=값` 줄(`f1=0.9796`)을 읽고 `katib-db-manager`를 통해 MySQL에 저장합니다. 그래서 학습 코드는 지표를 그냥 `print`하면 됩니다. 이를 위해 네임스페이스에 `katib.kubeflow.org/metrics-collector-injection=enabled` 라벨이 필요하며, standalone 매니페스트가 `kubeflow` 네임스페이스에 붙여 줍니다.
- 코드: 트라이얼 [`ml/tuning/trial.py`](../ml/tuning/trial.py) + `Dockerfile`(non-root), 배포 [`deploy/katib/`](../deploy/katib/) (`install.sh`, `build.sh`, `experiment.yaml`, `ui.sh`, `best_to_mlflow.py`)

### 15-1. 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/katib/*.sh
bash deploy/katib/install.sh      # kubectl apply -k ...katib-standalone?ref=v0.19.0 + 롤아웃 대기, 여러 번 실행해도 안전
```
- 확인: `kubectl -n kubeflow get pods | grep katib` → 4개 모두 `1/1 Running`

### 15-2. 트라이얼 이미지 빌드
**WSL**
```bash
bash deploy/katib/build.sh        # localhost:5001/mts-katib-trial:0.1.0 (python:3.12-slim + numpy/pandas/scikit-learn, uid 1000)
docker run --rm localhost:5001/mts-katib-trial:0.1.0 --contamination 0.01   # 로컬 확인: f1=... recall=... precision=...
```
- `trial.py`는 KFP 데모와 같은 합성 신호(requests/error_rate/p95_ms)로 학습용 3900분을 만들고, **학습에 없던** 평가용 1950분(강도가 다른 장애 5개)에서 F1·재현율·정밀도를 계산합니다. 시드 고정이라 같은 파라미터는 같은 결과가 나옵니다. `contamination`을 0.005→0.08로 바꾸면 F1이 0.77→0.99→0.50으로 달라집니다.

### 15-3. Experiment 실행
**WSL**
```bash
kubectl apply -f deploy/katib/experiment.yaml
kubectl -n kubeflow get experiment,trials          # 3개씩 병렬, 총 12개
kubectl -n kubeflow get experiment incident-detector-tuning   # STATUS Succeeded
```
- 설정: 목표 `f1` 최대화(`recall`, `precision`은 보조 지표), 알고리즘 `random`, `maxTrialCount 12`, `parallelTrialCount 3`, `maxFailedTrialCount 3`, 수집기 `StdOut`, 트라이얼 파드 요청 100m / 256Mi.
- 끝나면 사유는 `ExperimentMaxTrialsReached`(목표 0.999는 일부러 도달 불가로 둠 → 12개를 다 돎).

### 15-4. 결과 읽기
```bash
kubectl -n kubeflow get experiment incident-detector-tuning -o jsonpath='{.status.currentOptimalTrial}'
kubectl -n kubeflow get trials          # 각 트라이얼 상태
```
- 이번 실행: 12개 모두 성공, 0 실패. 최적 트라이얼 `incident-detector-tuning-hr6pxcrg` → `n_estimators=113`, `contamination=0.0105`, `max_samples=0.622` → **f1 0.9796** (recall 1.0, precision 0.96). 나머지는 F1 0.56~0.65대도 있어 `contamination`이 가장 큰 영향.
- **UI:** `bash deploy/katib/ui.sh` → http://127.0.0.1:8094/katib/ (루트 `/`는 404). 백그라운드 포트포워딩, PID `/tmp/katib-ui.pid`, 중지 `kill $(cat /tmp/katib-ui.pid); rm /tmp/katib-ui.pid`. Experiment 목록 → `incident-detector-tuning`에서 파라미터-지표 그래프와 트라이얼별 표를 봅니다.
- **MLflow에 기록(선택):** MLflow 포트포워딩(8092)이 떠 있는 상태에서
  ```bash
  ~/venvs/kfp/bin/python deploy/katib/best_to_mlflow.py   # 실험 mts-detection-tuning 에 최적 트라이얼 run 1개
  ```
  `currentOptimalTrial`을 `kubectl -o json`으로 읽어 파라미터와 지표를 기록합니다. 아직은 수동 실행이고, 최적 파라미터를 KFP 학습에 자동 반영하는 것은 다음 과제입니다.
- 다시 돌리려면 `kubectl -n kubeflow delete experiment incident-detector-tuning` 후 다시 apply (Experiment 이름은 재사용 불가).

### 15-5. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| Trial이 `Running`인데 파드가 안 생김, 컨트롤러 로그에 `Failed to mutate Trial's pod ... Get "https://localhost:5001/v2/": connection refused` | `command`를 안 주면 katib-controller가 레지스트리에서 이미지의 ENTRYPOINT를 조회하는데, 컨트롤러 파드에서 `localhost:5001`은 자기 자신이라 접근 불가 | 트라이얼 컨테이너에 `command: ["python","-u","/app/trial.py"]`를 명시 (조회 생략) |
| 지표가 안 잡힘(`Unavailable`) | 네임스페이스 라벨 없음, 또는 출력 형식이 `name=value`가 아님 | `kubectl get ns kubeflow --show-labels`로 `metrics-collector-injection=enabled` 확인, `print(f"f1={v:.4f}")` 형태 사용 |
| 첫 Experiment가 1~2분 멈춘 듯 | Suggestion 이미지(`suggestion-hyperopt`)를 ghcr.io에서 처음 받는 중 | 기다리기 (`kubectl -n kubeflow get pods`) |
| `kubectl delete experiment` 후 같은 이름 재생성이 막힘 | 이전 Trial/Suggestion 정리 중 | 삭제가 끝난 뒤(`--wait`) apply |

---
## 16. 데이터 공장 + 장애 감지 파이프라인 (실데이터 버전)

데모 파이프라인(`demo_detection.py`)은 컴포넌트 안에서 임시 데이터를 만들었다. 이제 데이터 공장의 **정답 사건 → 텔레메트리**를 쓰는 `ml/pipelines/detection.py`로 학습한다. 데모 파일은 Airflow DAG·Katib·예측 서버가 참조하므로 남겨 둔다. 입력 형식(`requests, error_rate, p95_ms`)과 모델 이름(`incident-detector`)이 같아서 예측 서버는 그대로 쓸 수 있다.

**1) 데이터 공장 로컬 실행 + 테스트** (python 컨테이너, 호스트 설치 없음)
```bash
bash scripts/gen_ground_truth.sh
# → data/generated/20261127_seed42/ (incidents, customers, order_attempts, claims, prices,
#    telemetry_events.csv, telemetry_1m.csv, manifest.json)  ※ git 제외, seed로 재생성
```

**2) 데이터 공장 이미지 빌드 → 로컬 레지스트리**
```bash
bash scripts/build_datafactory.sh 0.1.0
# → localhost:5001/mts-datafactory:0.1.0 (비루트 사용자 10001)
```
KFP 컴포넌트 `make_day`가 이 이미지를 base_image로 써서 데이터 공장 코드를 그대로 실행한다. 코드를 바꾸면 태그를 올려 다시 빌드하고 `detection.py`의 `FACTORY_IMAGE`도 바꾼다.

**3) 파이프라인 제출**
```bash
bash ml/run_in_docker.sh ml/pipelines/detection.py --host http://127.0.0.1:8090
```
흐름: 학습일(seed 42)·평가일(seed 43) 생성 → 1분×기능×통신사로 묶기 → Isolation Forest 학습·MLflow 등록(staging) → **다른 날** 기준 평가 → 장애 단위 재현율이 기준 이상이면 production.

| 지표 | 뜻 |
|---|---|
| `incident_recall` | 평가일 장애 중 잡은 비율 (승격 기준) |
| `mttd_minutes_mean` | 장애 시작 후 첫 경보까지 평균 분 |
| `false_alarms_per_day` | 장애 아닌 구간에서 연속 경보를 1건으로 센 수 |
| `row_precision` / `row_recall` | 1분 칸 단위 정밀도·재현율 |

**첫 실행 결과 (detection-factory-1, SUCCEEDED):** incident_recall 1.0, MTTD 평균 0.67분, **오경보 50건/일**, row precision 0.618 / recall 0.647 → v4 production 승격.
오경보가 운영 불가 수준이다. 원인: `contamination=0.05` 고정(평소 칸의 5%를 무조건 이상으로 봄), 장 시작 급증을 평소 같은 시각 기준선으로 보정하지 않음. 다음 할 일: 승격 기준에 오경보 상한 추가, 시간대 보정 입력, Katib로 contamination 탐색.

---
## 17. 클러스터 안 이미지 빌드 (Kaniko 포크) — 완료

> 번호 메모: 요청은 16절이었으나 16절이 이미 "데이터 공장"이라 17절로 두고 "다음 단계"를 18절로 밀었다.

- **왜:** 파이프라인·배포 작업이 이미지를 만들 때 docker 데몬이나 `docker.sock`을 파드에 마운트하면 노드 root를 내주는 것과 같다([ADR 0006](adr/0006-container-privileges.md), [0011](adr/0011-security-baseline.md)). 그래서 데몬 없이 파드 안에서 빌드해 레지스트리에 올린다. 로컬 개발 빌드(`docker build`)는 그대로 둔다.
- **도구 선택: Kaniko 포크 `ghcr.io/osscontainertools/kaniko:v1.29.2`** (2026-11-22 릴리스, 공개 이미지, 인증 없이 pull 됨)
  - 원본 GoogleContainerTools/kaniko는 2025년 보관됨. Chainguard 포크(`cgr.dev/chainguard/kaniko`)는 `docker manifest inspect`가 `FORBIDDEN` → 무료 pull 불가(유료 카탈로그).
  - osscontainertools 포크는 원본과 같은 CLI/동작에 버그·기능 패치를 계속 낸다. 이 클러스터에서 `privileged` 없이 바로 동작.
  - 비교 대안 BuildKit rootless(`moby/buildkit:rootless`(최신 v0.35.1), `buildctl-daemonless.sh`): 이미지는 받을 수 있으나 rootless는 seccomp·AppArmor를 `Unconfined`로 풀어야 하고 `/proc` 마운트 문제가 잦다. Kaniko는 root(UID 0)이긴 해도 capability를 줄인 채 seccomp `RuntimeDefault`로 돈다. 그래서 Kaniko 선택, BuildKit은 예비.
- 코드: [`deploy/build/`](../deploy/build/) (`namespace.yaml`, `build-in-cluster.sh`, `build-job.yaml`)

### 17-1. 실행
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/build/*.sh
bash deploy/build/build-in-cluster.sh serving/predictor mts-detector:incluster-$(date +%Y%m%d-%H%M%S)
# 마지막 줄: localhost:5001/mts-detector:incluster-<ts>
curl -s http://localhost:5001/v2/mts-detector/tags/list      # 태그 확인
```
- 네임스페이스 `build`·ServiceAccount `image-builder`(RBAC 없음, 토큰 마운트 끔)가 없으면 스크립트가 만든다.
- 빌드 컨텍스트: git 원격이 아직 없어서 **디렉터리를 `tar czf -`로 묶어 `kubectl run -i`의 stdin으로 전달**(`--context=tar://stdin`). 파드는 일회용(`--restart=Never`, 종료 시 삭제).
- 푸시 대상은 파드 안에서 `kind-registry:5000`(kind 도커 네트워크의 레지스트리 컨테이너, 파드 DNS로 풀림). 레지스트리가 평문 HTTP라 `--insecure --insecure-pull --skip-tls-verify`. 노드·호스트에서는 같은 이미지를 `localhost:5001/...`로 받는다.
- 이번 결과: `serving/predictor` 빌드 약 85초(pip 설치 포함), 푸시된 태그 `incluster-20261129-042308`.

### 17-2. 실행 증명
```bash
kubectl -n build run proof --rm -i --restart=Never --image=localhost:5001/mts-detector:incluster-<ts> \
  --command -- python -c "import kserve, mlflow; print('ok', mlflow.__version__)"
```
- 노드 containerd가 `localhost:5001`에서 pull 성공, 출력 `ok 3.18.0 uid 1000`(non-root로 실행). 파드는 `--rm`으로 삭제.

### 17-3. 보안 설정과 완화한 부분
| 항목 | 값 | 이유 |
|---|---|---|
| 네임스페이스 PSA | enforce `baseline`, warn/audit `restricted` | Kaniko가 root라 `restricted` 불가. privileged·hostPath는 baseline이 막음 |
| `privileged` | false | 필요 없음 |
| `runAsUser` | **0 (완화)** | 베이스 이미지 레이어를 `/`에 풀고 `RUN`을 실행하려면 root 필요 |
| capabilities | drop ALL 후 CHOWN, DAC_OVERRIDE, FOWNER, FSETID, SETUID, SETGID, SETFCAP, MKNOD, KILL만 추가 | 레이어 파일 소유권·권한 복원용(기본 집합 안) |
| `allowPrivilegeEscalation` | false | |
| `readOnlyRootFilesystem` | **(완화) 미적용** | 이미지를 루트 파일시스템에 풀어서 쓰기 필요 |
| seccomp | RuntimeDefault | Unconfined 아님 |
| SA 토큰 | 마운트 안 함 | 빌드는 K8s API를 쓰지 않음 |
| 리소스 | req 250m/512Mi, limit 2CPU/2Gi | |

- 결과 이미지는 Dockerfile의 `USER 1000`을 따르므로 **실행 이미지는 non-root**. 완화는 빌더 파드에만 있다.
- 남은 위험: 빌드 대상 Dockerfile의 `RUN`이 빌더 파드 안에서 root로 실행된다 → 신뢰하는 저장소의 Dockerfile만 빌드, 장기적으로 `build` 네임스페이스에 NetworkPolicy(레지스트리와 베이스 이미지 출처만 허용).

### 17-4. 문제 해결

| 증상 | 원인 | 해결 |
|---|---|---|
| `error resolving source context: gzip: invalid header` | `tar://stdin`은 gzip 된 tar를 기대하는데 비압축 tar를 보냄 | `tar -czf -` 사용 |
| `Warning: would violate PodSecurity "restricted"` | `warn: restricted` 라벨이 root 빌더를 경고(의도된 표시) | 무시 가능. 막힘(enforce)은 baseline 기준 |
| `cgr.dev/chainguard/kaniko` pull `FORBIDDEN` | 무료 이미지 아님 | osscontainertools 포크 사용 |
| 다음 파이프라인 연동 | stdin 컨텍스트는 대화형 실행 전용 | `deploy/build/build-job.yaml`(Job 템플릿, 아직 KFP/Airflow에 연결 안 함)에 git/PVC 컨텍스트로 |

---
## 18. Prometheus / Grafana 설치 — 완료

- **왜:** 플랫폼(Kafka·KServe·파드·노드)의 상태를 한곳에서 보고, 이상 시 알림 규칙으로 잡기 위해. kube-prometheus-stack(Prometheus Operator + Prometheus + Alertmanager + Grafana + kube-state-metrics + node-exporter) 차트 **94.2.1**(앱 v0.95.2), ns `monitoring`.
- 코드: [`deploy/monitoring/`](../deploy/monitoring/) (`install.sh`, `values-kind.yaml`, `monitors.yaml`, `rules.yaml`, `ui.sh`, `dashboards/`), Kafka 쪽 [`deploy/kafka/kafka-metrics-cm.yaml`](../deploy/kafka/kafka-metrics-cm.yaml)·`kafka-cluster.yaml`

### 18-1. 설치
**WSL**
```bash
cd /mnt/c/finllm/mts-guardian
sed -i 's/\r$//' deploy/monitoring/*.sh deploy/kafka/*.sh
kubectl apply -f deploy/kafka/kafka-metrics-cm.yaml     # JMX Exporter 설정 (Strimzi 예제)
kubectl apply -f deploy/kafka/kafka-cluster.yaml        # metricsConfig + kafkaExporter 추가 → 브로커 롤링 재시작(약 5분)
bash deploy/monitoring/install.sh                       # 반복 실행해도 안전 (idempotent)
```
- `install.sh`: ns 생성 → Grafana 관리자 Secret `grafana-admin`을 **없을 때만 무작위 20자로 생성** → `helm upgrade --install` → 대시보드·모니터·규칙 적용.
- 확인: `kubectl -n monitoring get pods` → 8개(alertmanager, grafana 3/3, kube-state-metrics, operator, node-exporter×3, prometheus 2/2) 모두 Running.
- kind 개발용 가벼운 설정: Prometheus 보관 3일·PVC 5Gi(`standard`), Alertmanager PVC 1Gi, 모든 파드에 requests/limits.

### 18-2. 접속과 로그인
```bash
bash deploy/monitoring/ui.sh        # Grafana http://127.0.0.1:8095 , Prometheus http://127.0.0.1:8096 (끄기: ui.sh stop)
kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d; echo
```
- Grafana 로그인: 사용자 `admin`, 비밀번호는 위 명령 출력. 기본값 `prom-operator`는 쓰지 않는다(ADR 0011). PID 파일 `/tmp/grafana-pf.pid`, `/tmp/prom-pf.pid`.
- 확인: 두 주소 모두 HTTP 200. Prometheus → Status → Targets 에 down 없음.

### 18-3. 무엇을 수집하나
| 대상 | 방식 | 확인 |
|---|---|---|
| 노드·파드·컨테이너(cAdvisor), kube-state-metrics, apiserver, coredns, 오퍼레이터, Grafana, Alertmanager | 차트 기본 ServiceMonitor | targets up |
| Kafka 브로커 3대 | `PodMonitor/strimzi-kafka`, 포트 9404(JMX Prometheus Exporter, Kafka CR `metricsConfig`) | `kafka_server_*` 시계열 |
| kafka-exporter | `PodMonitor/strimzi-kafka-exporter` (Kafka CR `kafkaExporter`) | 컨슈머 그룹이 있어야 `kafka_consumergroup_lag` 생김 |
| KServe predictor | `PodMonitor/kserve-predictor`, 컨테이너 포트 8080 `/metrics` (kserve SDK가 제공) | `request_predict_seconds_*` 히스토그램 |
| Airflow | **수집 안 함** — 차트의 `statsd.enabled: false`. 켜려면 values에서 statsd 활성화 + ServiceMonitor 필요(지금은 변경 안 함) | |
| MLflow | **수집 안 함** — `/metrics`가 404(서버를 `--expose-prometheus`로 띄우지 않음) | |
- 모든 모니터는 ns `monitoring`에 두고, `*SelectorNilUsesHelmValues: false`로 어느 네임스페이스·라벨의 모니터/규칙도 선택한다.

### 18-4. 대시보드 (Grafana 사이드카가 라벨 `grafana_dashboard: "1"` ConfigMap을 자동 로드)
- 폴더 `Kafka`: **Strimzi Kafka**, **Strimzi Kafka Exporter**(lag; 컨슈머 그룹이 없으면 비어 있음) — Strimzi 1.3.1 예제 JSON.
- 폴더 `MTS Guardian`: **MTS Guardian Platform** — 네임스페이스(kubeflow, kafka, airflow, mlflow, serving)별 Running/비Ready/재시작/Failed 파드, CPU·메모리, KServe 요청률·p50/p95 지연·predictor up, Kafka 복제부족/오프라인 파티션·브로커 수·토픽별 유입.
- 차트 기본 대시보드(Kubernetes / Compute Resources 등)도 함께 설치된다.

### 18-5. 알림 규칙 `deploy/monitoring/rules.yaml` (PrometheusRule `mts-guardian-platform`)
KafkaUnderReplicatedPartitions, KafkaOfflinePartitions, KafkaBrokerDown, KafkaConsumerLagHigh, IncidentDetectorPredictorDown, IncidentDetectorSlow, PlatformPodCrashLooping, PlatformPodNotReady. 현재 firing은 `Watchdog`(항상 울리는 정상 신호)뿐.

### 18-6. kind에서 끈 것
- `kubeControllerManager`, `kubeScheduler`, `kubeEtcd`, `kubeProxy` 스크레이프와 해당 기본 규칙(`defaultRules.rules.*`): kind에서 이 컴포넌트들이 메트릭을 127.0.0.1에만 열어 타깃이 영구 down → `TargetDown`·`KubeSchedulerDown` 류 알림이 계속 울림. 끄면 타깃 0 down.
- 배포용 kubeadm 클러스터에서는 각 컴포넌트의 `--bind-address`를 열고 다시 켜야 한다.

### 18-7. 문제 해결
| 증상 | 원인 | 해결 |
|---|---|---|
| 모니터·대시보드·규칙이 안 만들어짐 | `install.sh`를 다른 폴더로 복사해 실행하면 `cd "$(dirname "$0")"` 때문에 YAML을 못 찾음 | 저장소 안 경로 그대로 실행 |
| Kafka CR 수정 뒤 브로커가 차례로 재시작 | Strimzi가 JMX Exporter 설정 반영을 위해 롤링 업데이트 | 정상. `kubectl -n kafka wait kafka/mts-kafka --for=condition=Ready` |
| 대시보드 일부 패널 No data | 컨슈머 그룹이 없어 lag 지표 없음, predictor 요청이 없으면 지연 지표 없음 | 트래픽을 만든 뒤 다시 확인 |
| 규칙 알림이 방금 pending | 모니터 적용 직후 첫 평가에서 지표가 없음 | 1~2분 뒤 사라짐 |

---
## 19. 다음 단계 (예정)

- [x] Kubeflow Pipelines 단독 설치
- [x] Kafka (Strimzi, KRaft) 설치 + 송수신 검증
- [x] Airflow 설치 (차트 1.22.0 / Airflow 3.2.2) + 샘플 DAG 2개
- [x] MLflow 3.18.0 설치 + KFP 파이프라인 연동 (모델 `incident-detector`, alias staging/production)
- [x] KServe v0.21.0 (RawDeployment) + cert-manager 설치, MLflow `production` alias 모델 서빙
- [x] Katib v0.19.0 (standalone) + 장애 감지기 하이퍼파라미터 탐색 Experiment (최적 f1 0.9796)
- [x] Kaniko 포크(osscontainertools v1.29.2)로 클러스터 안에서 이미지 빌드 → `localhost:5001` 푸시
- [x] kube-prometheus-stack 94.2.1 (Prometheus/Alertmanager/Grafana) + Kafka·KServe 수집, 대시보드·알림 규칙
- [ ] Hyper-V VM 3대 + kubeadm 클러스터 (별도 문서)

진행하면서 이 문서에 단계를 계속 추가합니다.
