#!/usr/bin/env bash
# Airflow 설치/업그레이드 (여러 번 실행해도 안전). 실행할 때마다 새 이미지 태그로 빌드한다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
HERE="$(cd "$(dirname "$0")" && pwd)"
NS=airflow
CHART_VERSION="${CHART_VERSION:-1.22.0}"

kubectl config use-context kind-mts-guardian >/dev/null
kubectl get ns "$NS" >/dev/null 2>&1 || kubectl create ns "$NS"

helm repo add apache-airflow https://airflow.apache.org >/dev/null 2>&1 || true
helm repo update apache-airflow >/dev/null

TAG="$(bash "$HERE/build.sh" | tail -1)"
echo "image tag: $TAG"

# 이전 배포의 마이그레이션·사용자 생성 Job은 수정 불가(immutable)라 업그레이드 전에 지운다.
kubectl delete job -n airflow airflow-run-airflow-migrations airflow-create-user --ignore-not-found

# 마이그레이션이 느릴 수 있어 timeout 을 길게. --wait 로 모든 파드 Ready 까지 대기.
helm upgrade --install airflow apache-airflow/airflow \
  --version "$CHART_VERSION" -n "$NS" \
  -f "$HERE/values-kind.yaml" \
  --set images.airflow.tag="$TAG" \
  --timeout 20m --wait

kubectl -n "$NS" get pods --no-headers
