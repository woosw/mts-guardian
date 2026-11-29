#!/usr/bin/env bash
# 게이트웨이 포트포워딩: http://127.0.0.1:4000  (Ctrl+C로 종료)
# 앱을 WSL에서 직접 돌릴 때:
#   export LLM_GATEWAY_URL=http://127.0.0.1:4000
#   export LLM_API_KEY="$(kubectl -n llm get secret llm-app-key -o jsonpath='{.data.LLM_API_KEY}' | base64 -d)"
export PATH="$HOME/.local/bin:$PATH"
exec kubectl -n llm port-forward --address 127.0.0.1 svc/litellm 4000:4000
