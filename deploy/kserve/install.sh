#!/usr/bin/env bash
# cert-manager + KServe (RawDeployment/Standard 모드, Knative·Istio 없음)를 Helm으로 설치. idempotent.
# 공식 방법: Helm 차트 kserve-crd, kserve-resources (oci://ghcr.io/kserve/charts)
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
CTX=kind-mts-guardian
CERT_MANAGER_VERSION="${CERT_MANAGER_VERSION:-v1.21.3}"
KSERVE_VERSION="${KSERVE_VERSION:-v0.21.0}"
K="kubectl --context $CTX"
H="helm --kube-context $CTX"

echo "== cert-manager $CERT_MANAGER_VERSION"
$H upgrade --install cert-manager oci://quay.io/jetstack/charts/cert-manager \
  --version "$CERT_MANAGER_VERSION" -n cert-manager --create-namespace \
  --set crds.enabled=true --wait --timeout 5m

echo "== KServe CRD $KSERVE_VERSION"
$H upgrade --install kserve-crd oci://ghcr.io/kserve/charts/kserve-crd \
  --version "$KSERVE_VERSION" -n kserve --create-namespace --wait --timeout 5m

echo "== KServe controller $KSERVE_VERSION (RawDeployment)"
# 인그레스 컨트롤러가 없으므로 인그레스 리소스 생성 끔 (클러스터 안은 서비스 DNS로 호출)
$H upgrade --install kserve oci://ghcr.io/kserve/charts/kserve-resources \
  --version "$KSERVE_VERSION" -n kserve \
  --set kserve.controller.deploymentMode=RawDeployment \
  --set kserve.controller.gateway.disableIngressCreation=true \
  --wait --timeout 5m

$K -n kserve wait deploy --all --for=condition=Available --timeout=300s
echo "cert-manager $CERT_MANAGER_VERSION, KServe $KSERVE_VERSION (RawDeployment) 설치 완료"
