#!/usr/bin/env bash
# Strimzi 오퍼레이터를 Helm으로 설치 (idempotent).
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
STRIMZI_VERSION="${STRIMZI_VERSION:-1.3.1}"
NS=kafka
CTX="${CTX:-kind-mts-guardian}"   # kubeadm: KUBECONFIG=~/.kube/mts-kubeadm.conf CTX=kubernetes-admin@kubernetes
kubectl --context $CTX create namespace "$NS" --dry-run=client -o yaml | kubectl --context $CTX apply -f -
if ! helm upgrade --install strimzi oci://quay.io/strimzi-helm/strimzi-kafka-operator \
     --version "$STRIMZI_VERSION" -n "$NS" --kube-context $CTX; then
  echo "OCI 실패 -> 차트 저장소로 재시도"
  helm repo add strimzi https://strimzi.io/charts/ >/dev/null 2>&1 || true
  helm repo update >/dev/null
  helm upgrade --install strimzi strimzi/strimzi-kafka-operator \
     --version "$STRIMZI_VERSION" -n "$NS" --kube-context $CTX
fi
kubectl --context $CTX -n "$NS" wait deploy/strimzi-cluster-operator --for=condition=Available --timeout=300s
echo "Strimzi $STRIMZI_VERSION 설치 완료"
