#!/usr/bin/env bash
# kube-prometheus-stack 설치 (idempotent). 사용: bash deploy/monitoring/install.sh
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")"
CTX=kind-mts-guardian
NS=monitoring
CHART_VERSION="${CHART_VERSION:-94.2.1}"
K="kubectl --context $CTX"

$K create namespace "$NS" --dry-run=client -o yaml | $K apply -f -

# Grafana 관리자 Secret: 없을 때만 무작위 비밀번호로 생성 (다시 실행해도 유지)
if ! $K -n "$NS" get secret grafana-admin >/dev/null 2>&1; then
  PW="$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 20)"
  $K -n "$NS" create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-literal=admin-password="$PW"
fi

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --version "$CHART_VERSION" -n "$NS" --kube-context $CTX \
  -f values-kind.yaml --wait --timeout 10m

# 대시보드(ConfigMap)·규칙·모니터 적용
[ -d dashboards ] && $K apply -f dashboards/
[ -f monitors.yaml ] && $K apply -f monitors.yaml
[ -f rules.yaml ] && $K apply -f rules.yaml
echo "monitoring 설치 완료 (kube-prometheus-stack $CHART_VERSION)"
