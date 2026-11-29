#!/usr/bin/env bash
# Kubeflow Pipelines 단독 설치 (platform-agnostic: 내장 MySQL + 오브젝트 스토리지)
set -euo pipefail
KFP_VERSION="${KFP_VERSION:-2.18.2}"
BASE="github.com/kubeflow/pipelines/manifests/kustomize"

kubectl config use-context kind-mts-guardian

# 1) 클러스터 범위 리소스 (CRD, 네임스페이스 kubeflow)
kubectl apply -k "${BASE}/cluster-scoped-resources?ref=${KFP_VERSION}"
kubectl wait --for condition=established --timeout=60s crd/applications.app.k8s.io

# 2) KFP 본체
kubectl apply -k "${BASE}/env/platform-agnostic?ref=${KFP_VERSION}"

echo "설치 요청 완료. 파드 기동 대기: kubectl get pods -n kubeflow -w"
