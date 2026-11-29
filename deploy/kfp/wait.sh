#!/usr/bin/env bash
# KFP 파드가 모두 뜰 때까지 대기 (최대 15분)
set -uo pipefail
kubectl wait --for=condition=Available deployment --all -n kubeflow --timeout=900s
kubectl get pods -n kubeflow
