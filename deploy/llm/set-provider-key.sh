#!/usr/bin/env bash
# Gemini API 키를 게이트웨이 Secret에 넣는다. 사용자가 직접 실행 (키는 화면·히스토리에 남지 않게 숨김 입력).
#   bash deploy/llm/set-provider-key.sh
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
read -r -s -p "GEMINI_API_KEY 붙여 넣고 Enter (화면에 안 보임): " K; echo
[ -n "$K" ] || { echo "비어 있음, 취소"; exit 1; }
kubectl -n llm create secret generic litellm-provider --from-literal=GEMINI_API_KEY="$K" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset K
kubectl -n llm rollout restart deploy/litellm >/dev/null
kubectl -n llm rollout status deploy/litellm --timeout=300s
echo "적용 완료. 확인: bash deploy/llm/verify.sh"
