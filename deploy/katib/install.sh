#!/usr/bin/env bash
# Katib standalone 설치 (공식 kustomize: installs/katib-standalone). idempotent.
# ns kubeflow 에 katib-* 만 추가한다 (KFP 의 mysql 서비스/PVC 와 이름이 겹치지 않음: katib-mysql).
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
KATIB_VERSION="${KATIB_VERSION:-v0.19.0}"
K="kubectl --context kind-mts-guardian"

echo "== Katib $KATIB_VERSION"
$K apply -k "github.com/kubeflow/katib/manifests/v1beta1/installs/katib-standalone?ref=$KATIB_VERSION" 2>&1 | tail -3
for d in katib-mysql katib-db-manager katib-controller katib-ui; do
  $K -n kubeflow rollout status deploy/$d --timeout=300s
done
$K -n kubeflow get pods --no-headers | grep katib
