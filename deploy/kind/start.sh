#!/usr/bin/env bash
# WSL/PC 재시작 후 멈춘 kind 노드를 다시 켠다
set -euo pipefail
docker start kind-registry >/dev/null
docker start $(kind get nodes --name mts-guardian) >/dev/null
kubectl config use-context kind-mts-guardian >/dev/null
kubectl wait --for=condition=Ready nodes --all --timeout=180s
kubectl get nodes
