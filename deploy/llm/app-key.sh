#!/usr/bin/env bash
# 앱(backend)용 가상 키를 발급해 Secret `llm-app-key`(ns llm)에 둔다. 이미 있으면 건너뜀.
#   bash deploy/llm/app-key.sh            # 발급 (없을 때만)
#   bash deploy/llm/app-key.sh --rotate   # 새로 발급하고 이전 키 폐기
# 키 값은 화면에 찍지 않는다. 앱은 Secret에서 LLM_API_KEY / LLM_GATEWAY_URL을 읽는다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
NS=llm
SECRET=llm-app-key
URL_IN="http://litellm.llm.svc.cluster.local:4000"

if kubectl -n $NS get secret $SECRET >/dev/null 2>&1 && [ "${1:-}" != "--rotate" ]; then
  echo "가상 키 있음: Secret $NS/$SECRET (새로 받으려면 --rotate)"; exit 0
fi
OLD=""
if kubectl -n $NS get secret $SECRET >/dev/null 2>&1; then
  OLD="$(kubectl -n $NS get secret $SECRET -o jsonpath='{.data.LLM_API_KEY}' | base64 -d)"
fi

# 게이트웨이 파드 안에서 관리 API 호출 (마스터 키는 파드 환경변수에만 있음)
KEY="$(kubectl -n $NS exec -i deploy/litellm -c litellm -- python - "$OLD" <<'PY'
import json, os, sys, urllib.request
base = "http://127.0.0.1:4000"
hdr = {"Authorization": "Bearer " + os.environ["LITELLM_MASTER_KEY"], "Content-Type": "application/json"}
def call(path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers=hdr, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)
res = call("/key/generate", {
    "key_alias": "backend-" + __import__("time").strftime("%Y%m%d%H%M%S"),
    "models": ["extract-vision"],          # 이 키는 허용된 별칭만 부를 수 있음
    "metadata": {"service": "backend", "env": "kind-dev"},
    "rpm_limit": 10,                       # Gemini 무료 등급 한도 근처로 앱 쪽에서도 제한
    "max_budget": 5.0,                     # 유료 모델로 바꿨을 때 안전장치 (USD)
})
old = sys.argv[1] if len(sys.argv) > 1 else ""
if old:
    try: call("/key/delete", {"keys": [old]})
    except Exception as e: print("이전 키 폐기 실패:", e, file=sys.stderr)
print(res["key"])
PY
)"

kubectl -n $NS create secret generic $SECRET \
  --from-literal=LLM_API_KEY="$KEY" \
  --from-literal=LLM_GATEWAY_URL="$URL_IN" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
unset KEY OLD
echo "가상 키 저장: Secret $NS/$SECRET (LLM_API_KEY, LLM_GATEWAY_URL)"
