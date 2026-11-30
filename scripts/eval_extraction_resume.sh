#!/usr/bin/env bash
# LLM 추출 평가 이어 돌리기 (무료 등급 하루 한도로 중간에 끊겼을 때)
# 사용: scripts/eval_extraction_resume.sh [시작 번호]   (기본: 결과 파일에서 llm으로 처리된 마지막 다음부터)
# 앞서 대체(baseline_fallback)로 끝난 문장은 결과 파일에서 지우고 다시 LLM으로 평가한 뒤 전체를 집계한다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
DIR=data/generated/20261127_seed42
OUT=$DIR/extract_eval_llm_results.jsonl
KEEP=$(grep -c '"source": "llm"' "$OUT" 2>/dev/null || echo 0)
START=${1:-$(grep -n '"source": "baseline_fallback"' "$OUT" | head -1 | cut -d: -f1 | awk '{print $1-1}')}
head -n "$START" "$OUT" > "$OUT.tmp" && mv "$OUT.tmp" "$OUT"
echo "이어서 시작: $START 번째 다음부터 (기존 llm $KEEP건)"

kubectl -n llm port-forward --address 127.0.0.1 svc/litellm 4000:4000 >/dev/null 2>&1 &
PF=$!; trap 'kill $PF 2>/dev/null' EXIT; sleep 4
KEY="$(kubectl -n llm get secret llm-app-key -o jsonpath='{.data.LLM_API_KEY}' | base64 -d)"
docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=backend/src -e PROMPTS_DIR=/work/prompts \
  -e LLM_GATEWAY_URL=http://127.0.0.1:4000 -e LLM_API_KEY="$KEY" -e LLM_TIMEOUT=60 --network host \
  python:3.12-slim bash -c "
  python -m mts_guardian.llm.extraction.evaluate $DIR/extract_eval.jsonl --llm --sleep 7 --offset $START --out $OUT >/dev/null
  python -m mts_guardian.llm.extraction.evaluate $OUT --from-results --show-errors > $DIR/extract_eval_llm_report.json
"
grep -E '"(n_total|n_fallback|n|gate_pass)"' $DIR/extract_eval_llm_report.json
