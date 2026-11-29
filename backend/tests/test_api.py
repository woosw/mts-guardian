from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mts_guardian.api.main import create_app
from mts_guardian.data_factory.ground_truth import generate, write
from mts_guardian.db.session import Database
from mts_guardian.events import TOPIC_ATTEMPTS, TOPIC_INCIDENTS, MemoryBus
from mts_guardian.loader import _read, load
from mts_guardian.workers.handlers import handle_attempt, handle_incident

OPS = {"X-Role": "ops"}


@pytest.fixture(scope="module")
def day(tmp_path_factory) -> Path:
    d = date(2026, 11, 27)
    return write(generate(d, seed=7, n_customers=300), tmp_path_factory.mktemp("gen"), d, 7)


@pytest.fixture()
def env(day):
    db, bus = Database("sqlite://"), MemoryBus()
    load(db, day, leave_open=True, attempts=False)
    return db, bus, TestClient(create_app(db, bus)), day


def test_full_flow_via_workers(env):
    db, bus, client, day = env
    # 1) 앱 게이트웨이 → order-attempts → 워커 적재 (두 번 보내도 멱등)
    rows = _read(day / "order_attempts.jsonl")
    with db.Session() as s:
        assert sum(handle_attempt(s, r) for r in rows) == len(rows)
        assert sum(handle_attempt(s, r) for r in rows[:5]) == 0

    # 2) 운영팀이 장애 종료 → incident-events 발행
    inc = client.get("/incidents").json()[0]
    assert inc["status"] == "open"
    end = next(r for r in _read(day / "incidents.jsonl") if r["incident_id"] == inc["incident_id"])["end"]
    assert client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": end}).status_code == 403
    r = client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": end}, headers=OPS)
    assert r.status_code == 200
    topic, key, ev = bus.sent[-1]
    assert (topic, key, ev["type"]) == (TOPIC_INCIDENTS, inc["incident_id"], "incident_closed")

    # 3) 보상 워커: 영향 손님 전원에게 제안. 같은 이벤트 재처리해도 중복 없음
    with db.Session() as s:
        n = handle_incident(s, bus, ev)
        assert n > 0 and handle_incident(s, bus, ev) == n
    offers = client.get("/ops/decisions", params={"incident_id": inc["incident_id"]}, headers=OPS).json()
    assert len(offers) == n and all(o["rule_version"] == "v1" for o in offers)

    # 4) 손님 원탭 수락, 두 번은 안 됨, 남의 판정은 404
    o = offers[0]
    h = {"X-Customer-Id": o["customer_id"]}
    assert [d["id"] for d in client.get("/me/decisions", headers=h).json()] == [o["id"]]
    assert client.post(f"/me/decisions/{o['id']}", json={"action": "accept"}, headers=h).json()["status"] == "accepted"
    assert client.post(f"/me/decisions/{o['id']}", json={"action": "dispute"}, headers=h).status_code == 409
    assert client.post(f"/me/decisions/{o['id']}", json={"action": "accept"},
                       headers={"X-Customer-Id": "C999999"}).status_code == 404
    actions = [a["action"] for a in client.get("/ops/audit", headers=OPS).json()]
    assert {"incident_closed", "decision_made", "decision_accepted"} <= set(actions)


def test_claim_endpoint_uses_records_not_claim(env):
    db, bus, client, day = env
    with db.Session() as s:
        for r in _read(day / "order_attempts.jsonl"):
            handle_attempt(s, r)
    for inc in _read(day / "incidents.jsonl"):
        client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": inc["end"]}, headers=OPS)
    a = next(r for r in _read(day / "order_attempts.jsonl") if r["incident_id"])
    body = {"symbol": a["symbol"], "side": a["side"], "order_type": a["order_type"],
            "price": a["price"], "qty": a["qty"] * 10, "time": a["ts"]}  # 수량을 부풀려 주장
    r = client.post("/me/claims", json=body, headers={"X-Customer-Id": a["customer_id"]})
    assert r.status_code == 201
    out = r.json()
    assert out["category"] == "incident_failure" and "qty" in out["diffs"]
    item = next(i for i in out["decision"]["items"] if i["attempt_id"] == a["attempt_id"])
    assert item["qty"] <= a["qty"]  # 보상 수량은 기록 기준

    # 시도 기록 없는 손님의 청구 → 판정 없음
    with_attempts = {r["customer_id"] for r in _read(day / "order_attempts.jsonl")}
    nobody = next(c["customer_id"] for c in _read(day / "customers.jsonl")
                  if c["customer_id"] not in with_attempts)
    r = client.post("/me/claims", json={**body, "qty": 10}, headers={"X-Customer-Id": nobody})
    assert r.status_code == 201
    assert r.json()["category"] == "no_record" and r.json()["decision"] is None


def test_text_claim(env, monkeypatch):
    monkeypatch.delenv("LLM_GATEWAY_URL", raising=False)  # 규칙 기반 추출
    db, bus, client, day = env
    with db.Session() as s:
        for r in _read(day / "order_attempts.jsonl"):
            handle_attempt(s, r)
    for inc in _read(day / "incidents.jsonl"):
        client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": inc["end"]}, headers=OPS)
    from mts_guardian.data_factory.ground_truth import SYMBOLS
    a = next(r for r in _read(day / "order_attempts.jsonl") if r["incident_id"])
    name = next(s[1] for s in SYMBOLS if s[0] == a["symbol"])
    hh, mm = a["ts"][11:13], a["ts"][14:16]
    side = "사려고" if a["side"] == "buy" else "팔려고"
    text = f"저 김민준이고 010-2345-6789입니다. {int(hh)}시 {int(mm)}분에 {name} {a['qty']}주 {side} 했는데 안 됐어요"
    r = client.post("/me/claims/text", json={"text": text, "date": a["ts"][:10]},
                    headers={"X-Customer-Id": a["customer_id"]})
    out = r.json()
    assert r.status_code == 201 and out["status"] == "submitted", out
    assert out["claim"]["category"] == "incident_failure" and out["extraction"]["source"] == "baseline"
    r = client.post("/me/claims/text", json={"text": "주문이 안 됐어요 확인 좀", "date": "2026-11-27"},
                    headers={"X-Customer-Id": a["customer_id"]})
    assert r.json()["status"] == "need_more_info" and "symbol" in r.json()["missing"]
    actions = [x["action"] for x in client.get("/ops/audit", headers=OPS).json()]
    assert "claim_submitted" in actions


def test_validation(env):
    _, _, client, _ = env
    h = {"X-Customer-Id": "C000001"}
    assert client.post("/me/claims", json={"symbol": "005930", "side": "hold", "qty": 1,
                                           "time": "x"}, headers=h).status_code == 422
    assert client.post("/me/claims", json={"symbol": "005930", "side": "buy", "qty": 0,
                                           "time": "x"}, headers=h).status_code == 422
    assert client.get("/me/decisions").status_code == 422  # 헤더 없음
    assert client.get("/healthz").json() == {"ok": True}
    assert TOPIC_ATTEMPTS == "order-attempts"
