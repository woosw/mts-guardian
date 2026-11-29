#!/usr/bin/env bash
# 문장 청구서 추출 평가 세트 생성 + 평가. LLM_GATEWAY_URL이 있으면 게이트웨이(LLM)도 평가한다.
# 사용: scripts/eval_extraction.sh [--gate]   (CI에서는 --gate: 기준 미달이면 실패)
set -euo pipefail
cd "$(dirname "$0")/.."
DIR=data/generated/20261127_seed42
docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=backend/src -e PROMPTS_DIR=/work/prompts \
  -e LLM_GATEWAY_URL="${LLM_GATEWAY_URL:-}" -e LLM_API_KEY="${LLM_API_KEY:-}" --network host \
  python:3.12-slim bash -c "
  [ -f $DIR/claims.jsonl ] || python -m mts_guardian.data_factory.ground_truth --date 2026-11-27 --seed 42 --out data/generated >/dev/null
  python -m mts_guardian.llm.extraction.utterances $DIR --n 100
  echo '== baseline'; python -m mts_guardian.llm.extraction.evaluate $DIR/extract_eval.jsonl ${1:-}
  if [ -n \"\$LLM_GATEWAY_URL\" ]; then echo '== llm'; python -m mts_guardian.llm.extraction.evaluate $DIR/extract_eval.jsonl --llm ${1:-}; fi
"
