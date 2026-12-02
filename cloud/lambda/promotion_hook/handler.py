"""모델 승격 연동: 학습 Job 성공 웹훅 → UC 모델 champion 버전을 서빙 엔드포인트에 반영.

트리거: Databricks Job webhook_notifications(on_success) → Lambda Function URL (Basic 인증).
CANARY_PERCENT > 0 이면 새 버전에 그 비율만, 나머지는 기존 버전에 보낸다.
의존성: 표준 라이브러리 + boto3.
"""
import base64
import hmac
import json
import os
import urllib.parse
import urllib.request

import boto3

ssm = boto3.client("ssm")
_cache: dict[str, str] = {}


def secret(name: str) -> str:
    if name not in _cache:
        _cache[name] = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    return _cache[name]


def dbx(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{os.environ['DATABRICKS_HOST'].rstrip('/')}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {secret(os.environ['TOKEN_PARAM'])}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def authorized(headers: dict) -> bool:
    auth = headers.get("authorization", "")
    if not auth.startswith("Basic "):
        return False
    try:
        _, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
    except Exception:
        return False
    return hmac.compare_digest(pw, secret(os.environ["HOOK_SECRET_PARAM"]))


def respond(status: int, body: dict) -> dict:
    print(json.dumps({"status": status, **body}, ensure_ascii=False))
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def plan_config(model: str, new_v: str, current: list[dict], canary: int) -> dict:
    """새 버전 엔티티와 트래픽 비율. 카나리면 기존 1개를 남긴다."""
    new = {"name": f"champion-v{new_v}", "entity_name": model, "entity_version": new_v,
           "workload_size": "Small", "scale_to_zero_enabled": True}
    old = next((e for e in current if e.get("entity_version") != new_v), None)
    if canary <= 0 or canary >= 100 or old is None:
        return {"served_entities": [new],
                "traffic_config": {"routes": [{"served_model_name": new["name"], "traffic_percentage": 100}]}}
    keep = {k: old[k] for k in ("name", "entity_name", "entity_version", "workload_size", "scale_to_zero_enabled")
            if k in old}
    return {"served_entities": [keep, new],
            "traffic_config": {"routes": [
                {"served_model_name": keep["name"], "traffic_percentage": 100 - canary},
                {"served_model_name": new["name"], "traffic_percentage": canary}]}}


def handler(event, context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if not authorized(headers):
        return respond(401, {"error": "unauthorized"})

    model = os.environ["UC_MODEL"]
    endpoint = os.environ["SERVING_ENDPOINT"]
    alias = dbx("GET", f"/api/2.1/unity-catalog/models/{urllib.parse.quote(model)}/aliases/champion")
    new_v = str(alias["version"])

    ep = dbx("GET", f"/api/2.0/serving-endpoints/{endpoint}")
    current = (ep.get("config") or {}).get("served_entities", [])
    if any(str(e.get("entity_version")) == new_v for e in current):
        return respond(200, {"result": "already-serving", "version": new_v})

    cfg = plan_config(model, new_v, current, int(os.environ.get("CANARY_PERCENT", "0")))
    dbx("PUT", f"/api/2.0/serving-endpoints/{endpoint}/config", cfg)
    return respond(200, {"result": "updated", "version": new_v,
                         "routes": cfg["traffic_config"]["routes"]})
