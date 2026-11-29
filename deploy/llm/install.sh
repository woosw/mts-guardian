#!/usr/bin/env bash
# LiteLLM 게이트웨이 설치 (kind mts-guardian, ns llm). 다시 실행해도 안전하다.
#   bash deploy/llm/install.sh
# 비밀 값은 모두 여기서 생성해 Secret에만 둔다 (파일·Git에 남기지 않음, ADR 0011).
# 상용 API 키(GEMINI_API_KEY)는 사용자가 set-provider-key.sh로 직접 넣는다.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export PATH="$HOME/.local/bin:$PATH"
kubectl config use-context kind-mts-guardian >/dev/null

UPSTREAM="ghcr.io/berriai/litellm@sha256:83ead050a8e93842f3468a6cad3c43a0abb267915cdc84a0db8354cfd42dfd7c"  # v1.111.1
IMAGE="localhost:5001/litellm:v1.111.1"
if ! docker manifest inspect --insecure "$IMAGE" >/dev/null 2>&1; then
  docker pull -q "$UPSTREAM"
  docker tag "$UPSTREAM" "$IMAGE"
  docker push -q "$IMAGE"
fi

kubectl create namespace llm --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl label namespace llm pod-security.kubernetes.io/enforce=baseline --overwrite >/dev/null

rand() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
have() { kubectl -n llm get secret "$1" >/dev/null 2>&1; }

if ! have llm-postgres-auth; then
  kubectl -n llm create secret generic llm-postgres-auth --from-literal=password="$(rand 32)" >/dev/null
  echo "Secret 생성: llm-postgres-auth"
fi
PGPW="$(kubectl -n llm get secret llm-postgres-auth -o jsonpath='{.data.password}' | base64 -d)"
kubectl -n llm create secret generic litellm-db \
  --from-literal=DATABASE_URL="postgresql://litellm:${PGPW}@llm-postgres.llm.svc.cluster.local:5432/litellm" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset PGPW

if ! have litellm-master; then
  kubectl -n llm create secret generic litellm-master \
    --from-literal=LITELLM_MASTER_KEY="sk-$(rand 40)" \
    --from-literal=LITELLM_SALT_KEY="sk-$(rand 40)" >/dev/null
  echo "Secret 생성: litellm-master (SALT_KEY는 바꾸면 저장된 키를 못 읽으니 절대 교체 금지)"
fi

if ! have litellm-provider; then
  # 자리표시자. 실제 키는 사용자가 set-provider-key.sh로 넣는다.
  kubectl -n llm create secret generic litellm-provider --from-literal=GEMINI_API_KEY="unset" >/dev/null
  echo "Secret 생성: litellm-provider (GEMINI_API_KEY 미설정)"
fi

# Langfuse 프로젝트 키를 langfuse 네임스페이스에서 복사 (클러스터 안 주소로 전송)
LF_PK="$(kubectl -n langfuse get secret langfuse-init -o jsonpath='{.data.LANGFUSE_INIT_PROJECT_PUBLIC_KEY}' | base64 -d)"
LF_SK="$(kubectl -n langfuse get secret langfuse-init -o jsonpath='{.data.LANGFUSE_INIT_PROJECT_SECRET_KEY}' | base64 -d)"
kubectl -n llm create secret generic litellm-langfuse \
  --from-literal=LANGFUSE_PUBLIC_KEY="$LF_PK" \
  --from-literal=LANGFUSE_SECRET_KEY="$LF_SK" \
  --from-literal=LANGFUSE_HOST="http://langfuse-web.langfuse.svc.cluster.local:3000" \
  --from-literal=LANGFUSE_OTEL_HOST="http://langfuse-web.langfuse.svc.cluster.local:3000" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset LF_PK LF_SK

kubectl -n llm create configmap litellm-config --from-file=config.yaml="$HERE/config.yaml" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
HASH="$(sha256sum "$HERE/config.yaml" | cut -c1-12)"

sed -e "s#__IMAGE__#$IMAGE#g" -e "s#__CONFIG_HASH__#$HASH#" "$HERE/litellm.yaml" \
  | kubectl apply -f -
kubectl -n llm rollout status statefulset/llm-postgres --timeout=300s
kubectl -n llm rollout status deploy/litellm --timeout=600s

bash "$HERE/app-key.sh"
