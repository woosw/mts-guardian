"""모의 주문·시세 API, 그리고 저장소의 API 명세(docs/api/openapi.json)와 코드가 같은지."""
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mts_guardian.api.main import create_app
from mts_guardian.data_factory.ground_truth import generate, write
from mts_guardian.db.session import Database
from mts_guardian.events import TOPIC_ATTEMPTS, MemoryBus
from mts_guardian.loader import _read, load

SPEC = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


@pytest.fixture(scope="module")
def day(tmp_path_factory) -> Path:
    d = date(2026, 11, 27)
    return write(generate(d, seed=7, n_customers=300), tmp_path_factory.mktemp("gen"), d, 7)


@pytest.fixture()
def env(day):
    db, bus = Database("sqlite://"), MemoryBus()
    load(db, day, leave_open=True, attempts=False)
    return bus, TestClient(create_app(db, bus)), day


def _hit_customer(day, inc):
    """장애 범위에 드는 손님."""
    for c in _read(day / "customers.jsonl"):
        if inc["scope_os"] in ("all", c["os"]) and inc["scope_telecom"] in ("all", c["telecom"]):
            return c
    raise AssertionError


def test_quotes(env):
    _, client, _ = env
    syms = client.get("/symbols").json()
    assert syms[0]["symbol"] == "005930"
    q = client.get("/quotes/005930", params={"at": "2026-11-27T10:00:00+09:00"}).json()
    assert q["ts"] <= "2026-11-27T10:00:00+09:00" and q["series"][-1] == q["close"]
    assert client.get("/quotes/999999").status_code == 404


def test_order_fails_during_incident_and_fills_after(env):
    bus, client, day = env
    inc = next(i for i in _read(day / "incidents.jsonl") if "order" in i["affected_features"])
    c = _hit_customer(day, inc)
    h = {"X-Customer-Id": c["customer_id"]}
    body = {"symbol": "005930", "side": "sell", "qty": 1}
    r = client.post("/me/orders", json=body, params={"at": inc["start"]}, headers=h)
    assert r.status_code == 201
    o = r.json()
    assert o["status"] == "failed" and o["incident_id"] == inc["incident_id"] and o["error_text"]
    assert bus.sent[-1][0] == TOPIC_ATTEMPTS

    # 장애 종료 뒤에는 체결
    client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": inc["end"]},
                headers={"X-Role": "ops"})
    o2 = client.post("/me/orders", json=body, params={"at": inc["end"]}, headers=h).json()
    assert o2["status"] == "filled" and o2["incident_id"] is None
    mine = client.get("/me/orders", headers=h).json()
    assert {o["attempt_id"], o2["attempt_id"]} <= {x["attempt_id"] for x in mine}
    me = client.get("/me", headers=h).json()
    assert me["account_masked"].startswith("999-") and "*" in me["account_masked"]


def test_inline_workers_offer_on_close(env, monkeypatch):
    """개발 모드: 장애 종료 즉시 보상 제안 (Kafka 워커 없이)."""
    monkeypatch.setenv("INLINE_WORKERS", "1")
    _, client, day = env
    inc = next(i for i in _read(day / "incidents.jsonl") if "order" in i["affected_features"])
    c = _hit_customer(day, inc)
    h = {"X-Customer-Id": c["customer_id"]}
    client.post("/me/orders", json={"symbol": "005930", "side": "sell", "qty": 1},
                params={"at": inc["start"]}, headers=h)
    client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": inc["end"]},
                headers={"X-Role": "ops"})
    offers = client.get("/me/decisions", headers=h).json()
    assert [o["incident_id"] for o in offers] == [inc["incident_id"]]


def test_order_validation(env):
    _, client, _ = env
    h = {"X-Customer-Id": "C000001"}
    at = {"at": "2026-11-27T10:00:00+09:00"}
    assert client.post("/me/orders", json={"symbol": "5930", "side": "buy", "qty": 1},
                       params=at, headers=h).status_code == 422
    assert client.post("/me/orders", json={"symbol": "005930", "side": "buy", "qty": 0},
                       params=at, headers=h).status_code == 422


def test_spec_file_matches_code():
    """명세 우선: docs/api/openapi.json 이 기준. 코드를 바꾸면 scripts/export_openapi.sh 로 갱신."""
    code = create_app(Database("sqlite://"), MemoryBus()).openapi()
    assert SPEC.exists(), "bash scripts/export_openapi.sh"
    assert json.loads(SPEC.read_text(encoding="utf-8")) == code, "명세와 코드가 다르다: bash scripts/export_openapi.sh"
