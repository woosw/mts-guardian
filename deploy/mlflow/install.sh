#!/usr/bin/env bash
# MLflow 설치 (멱등): 이미지 빌드/푸시 → helm upgrade --install (ns mlflow) → Ready 대기
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")"
CTX=kind-mts-guardian
TAG="$(bash build.sh)"
helm --kube-context "$CTX" upgrade --install mlflow ../helm/mlflow -n mlflow --create-namespace \
  --set image.tag="$TAG" --wait --timeout 8m
kubectl --context "$CTX" -n mlflow get pods --no-headers
echo "MLflow: mlflow.mlflow.svc.cluster.local:5000 (image tag $TAG)"
