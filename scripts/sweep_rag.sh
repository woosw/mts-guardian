#!/usr/bin/env bash
# RAG 검색 구성 비교 (우리 평가기: 적중·문서에 없음·인용). 결과 data/rag_sweep.json
# 사용: scripts/sweep_rag.sh [--quick]   (MLFLOW_TRACKING_URI 가 있으면 실험 rag-retrieval 에 기록)
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e HF_HOME=/hf -v mts-hf-cache:/hf \
  -e MLFLOW_TRACKING_URI="${MLFLOW_TRACKING_URI:-}" --network host \
  -v "$PWD":/work -w /work localhost:5001/mts-ml:0.4.0 python ml/analysis/sweep_rag.py "$@"
