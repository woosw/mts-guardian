#!/usr/bin/env bash
# 게이트웨이 확인: 상태, 앱 키로 모델 목록, (키가 있으면) extract-vision에 JSON 스키마 호출.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
kubectl -n llm get pods --no-headers | awk '{print "  pod", $1, $3}'
kubectl -n llm exec -i deploy/litellm -c litellm -- python - <<'PY'
import json, os, urllib.request, urllib.error, subprocess
base = "http://127.0.0.1:4000"
def get(path, key):
    req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
mk = os.environ["LITELLM_MASTER_KEY"]
print("  readiness:", get("/health/readiness", mk).get("status"))
print("  models:", [m["id"] for m in get("/v1/models", mk)["data"]])
print("  gemini key set:", os.environ.get("GEMINI_API_KEY", "unset") != "unset")
PY
# 앱 키로 실제 호출 (앱과 같은 경로: 가상 키 + 별칭 + json_schema strict + metadata)
APPKEY="$(kubectl -n llm get secret llm-app-key -o jsonpath='{.data.LLM_API_KEY}' | base64 -d)"
kubectl -n llm exec -i deploy/litellm -c litellm -- env APPKEY="$APPKEY" python - <<'PY'
import json, os, urllib.request, urllib.error
if os.environ.get("GEMINI_API_KEY", "unset") == "unset":
    print("  호출 시험 건너뜀: GEMINI_API_KEY 미설정 (bash deploy/llm/set-provider-key.sh)"); raise SystemExit
body = {
  "model": "extract-vision",
  "messages": [{"role": "user", "content": "주문 화면 문구: '삼성전자 10주 매수 주문 실패 (오류 E503) 09:31'. 정보를 추출해."}],
  "response_format": {"type": "json_schema", "json_schema": {"name": "order", "strict": True, "schema": {
     "type": "object", "additionalProperties": False,
     "properties": {"stock": {"type": "string"}, "qty": {"type": "integer"}, "side": {"type": "string", "enum": ["buy", "sell"]},
                    "error_code": {"type": "string"}, "time": {"type": "string"}},
     "required": ["stock", "qty", "side", "error_code", "time"]}}},
  "metadata": {"prompt_version": "verify-v0", "task": "gateway-verify"},
}
req = urllib.request.Request("http://127.0.0.1:4000/v1/chat/completions", data=json.dumps(body).encode(),
      headers={"Authorization": "Bearer " + os.environ["APPKEY"], "Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=90) as r: res = json.load(r)
    print("  model:", res.get("model"), "| tokens:", res.get("usage", {}).get("total_tokens"))
    print("  output:", res["choices"][0]["message"]["content"])
except urllib.error.HTTPError as e:
    print("  HTTP", e.code, e.read().decode()[:400])
PY
unset APPKEY
