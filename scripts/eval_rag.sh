#!/usr/bin/env bash
# RAG 검색·답변 평가 (설계 7-6 기준). 기본은 가벼운 구성(형태소+해시 임베딩), --ml 이면 ML 이미지(bge-m3 등).
# 사용: scripts/eval_rag.sh [evaluate 인자...]      예) scripts/eval_rag.sh --method bm25
#       scripts/eval_rag.sh --ml --embedder st:BAAI/bge-m3 --gate
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "${1:-}" = "--ml" ]; then
  shift
  docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=backend/src -v mts-hf-cache:/home/app/.cache/huggingface \
    -e LLM_GATEWAY_URL="${LLM_GATEWAY_URL:-}" -e LLM_API_KEY="${LLM_API_KEY:-}" --network host \
    localhost:5001/mts-ml:0.4.0 python -m mts_guardian.rag.evaluate "$@"
else
  docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=backend/src -v mts-pip-cache:/root/.cache/pip \
    -e LLM_GATEWAY_URL="${LLM_GATEWAY_URL:-}" -e LLM_API_KEY="${LLM_API_KEY:-}" --network host \
    python:3.12-slim bash -c "pip install -q --root-user-action=ignore numpy==2.1.3 kiwipiepy==0.24.1 && python -m mts_guardian.rag.evaluate $*"
fi
