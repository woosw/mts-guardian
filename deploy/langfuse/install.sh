#!/usr/bin/env bash
# Langfuse 설치 (idempotent). 차트 langfuse/langfuse 2.3.0 (앱 4.83.0), ns langfuse.
# 비밀은 전부 여기서 무작위 생성해 Secret으로만 둔다 (이미 있으면 건드리지 않음 → 재실행해도 안 바뀜).
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
CTX=kind-mts-guardian
NS=langfuse
CHART_VERSION=2.3.0
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
K="kubectl --context $CTX -n $NS"

hex() { openssl rand -hex "$1"; }
have() { $K get secret "$1" >/dev/null 2>&1; }

kubectl --context $CTX create namespace $NS --dry-run=client -o yaml | kubectl --context $CTX apply -f - >/dev/null
kubectl --context $CTX label namespace $NS pod-security.kubernetes.io/enforce=baseline --overwrite >/dev/null

# 1) 앱 비밀 (SALT·ENCRYPTION_KEY는 잃으면 복구 불가 → 재생성 금지)
have langfuse-secrets || $K create secret generic langfuse-secrets \
  --from-literal=nextauth-secret="$(hex 32)" \
  --from-literal=salt="$(hex 32)" \
  --from-literal=encryption-key="$(hex 32)"          # 64자 hex(256bit) 필수

# 2) 초기 사용자·프로젝트 키 (LANGFUSE_INIT_*; web에만 주입). 최초 기동 때 한 번만 적용된다.
have langfuse-init || $K create secret generic langfuse-init \
  --from-literal=LANGFUSE_INIT_USER_EMAIL="admin@example.com" \
  --from-literal=LANGFUSE_INIT_USER_PASSWORD="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)" \
  --from-literal=LANGFUSE_INIT_PROJECT_PUBLIC_KEY="pk-lf-$(cat /proc/sys/kernel/random/uuid)" \
  --from-literal=LANGFUSE_INIT_PROJECT_SECRET_KEY="sk-lf-$(cat /proc/sys/kernel/random/uuid)"

# 3) 저장소 비밀번호 (키 이름은 차트·서브차트가 기대하는 이름 그대로)
if ! have langfuse-postgresql-auth; then
  PGPW="$(hex 16)"
  $K create secret generic langfuse-postgresql-auth \
    --from-literal=POSTGRES_USER=postgres --from-literal=POSTGRES_PASSWORD="$PGPW" \
    --from-literal=POSTGRES_DB=langfuse \
    --from-literal=USERDB_USER=langfuse --from-literal=USERDB_PASSWORD="$PGPW"
fi
have langfuse-redis-auth || $K create secret generic langfuse-redis-auth --from-literal=default="$(hex 16)"
have langfuse-clickhouse-auth || $K create secret generic langfuse-clickhouse-auth --from-literal=password="$(hex 16)"
if ! have langfuse-s3-auth; then
  S3KEY=langfuse; S3SEC="$(hex 20)"
  S3CFG="{\"identities\":[{\"name\":\"$S3KEY\",\"credentials\":[{\"accessKey\":\"$S3KEY\",\"secretKey\":\"$S3SEC\"}],\"actions\":[\"Admin\",\"Read\",\"Write\",\"List\",\"Tagging\"]}]}"
  $K create secret generic langfuse-s3-auth \
    --from-literal=accessKey="$S3KEY" --from-literal=secretKey="$S3SEC" \
    --from-literal=seaweedfs_s3_config="$S3CFG"
fi

# 4) ClickHouse (직접 배포, 단일 노드)
$K apply -f "$HERE/clickhouse.yaml"

# 5) 차트
helm repo add langfuse https://langfuse.github.io/langfuse-k8s >/dev/null 2>&1 || true
helm repo update langfuse >/dev/null
helm upgrade --install langfuse langfuse/langfuse --version "$CHART_VERSION" \
  --kube-context $CTX -n $NS -f "$HERE/values-kind.yaml" --wait --timeout 15m

$K rollout status statefulset/clickhouse --timeout=10m
$K get pods --no-headers
echo "OK -> bash $HERE/ui.sh  (http://127.0.0.1:8097)"
