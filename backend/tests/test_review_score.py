"""청구 검토 점수(claim-anomaly) 연결: 점수는 붙지만 판정과 분리, 모델 서버 장애면 점수 없이 그대로."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from mts_guardian.review import client as review
from mts_guardian.review.features import FEATURES


class _H(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _H.seen.append(body)
        out = json.dumps({"predictions": [{"anomaly_score": 0.91}], "model_name": "claim-anomaly",
                          "model_version": "7"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def fake_predictor(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _H.seen.clear()
    monkeypatch.setenv("REVIEW_SCORE_URL", f"http://127.0.0.1:{srv.server_port}/v1/models/claim-anomaly:predict")
    yield _H.seen
    srv.shutdown()


def test_disabled_without_url(monkeypatch):
    monkeypatch.delenv("REVIEW_SCORE_URL", raising=False)
    assert review.score({"x": 1}) is None


def test_server_down_returns_none(monkeypatch):
    monkeypatch.setenv("REVIEW_SCORE_URL", "http://127.0.0.1:9/v1/models/claim-anomaly:predict")
    monkeypatch.setenv("REVIEW_SCORE_TIMEOUT", "0.2")
    assert review.score({"x": 1}) is None


def test_score_parsed(fake_predictor):
    r = review.score({"x": 1})
    assert r.score == 0.91 and r.model == "claim-anomaly/7"
    assert fake_predictor[0] == {"instances": [{"x": 1}]}


# ---- API 경로: 같은 청구를 점수 있이/없이 내도 보상 판정은 같다 ----
@pytest.fixture(scope="module")
def day(tmp_path_factory):
    from datetime import date

    from mts_guardian.data_factory.ground_truth import generate, write
    d = date(2026, 11, 27)
    return write(generate(d, seed=7, n_customers=300), tmp_path_factory.mktemp("gen"), d, 7)


def _claim(day, monkeypatch, url):
    from fastapi.testclient import TestClient

    from mts_guardian.api.main import create_app
    from mts_guardian.db.session import Database
    from mts_guardian.events import MemoryBus
    from mts_guardian.loader import _read, load
    from mts_guardian.workers.handlers import handle_attempt

    if url:
        monkeypatch.setenv("REVIEW_SCORE_URL", url)
    else:
        monkeypatch.setenv("REVIEW_SCORE_URL", "http://127.0.0.1:9/v1/models/claim-anomaly:predict")
        monkeypatch.setenv("REVIEW_SCORE_TIMEOUT", "0.2")  # 모델 서버 장애
    db, bus = Database("sqlite://"), MemoryBus()
    load(db, day, leave_open=True, attempts=False)
    client = TestClient(create_app(db, bus))
    with db.Session() as s:
        for r in _read(day / "order_attempts.jsonl"):
            handle_attempt(s, r)
    ops = {"X-Role": "ops"}
    for inc in _read(day / "incidents.jsonl"):
        client.post(f"/ops/incidents/{inc['incident_id']}/close", json={"end": inc["end"]}, headers=ops)
    a = next(r for r in _read(day / "order_attempts.jsonl") if r["incident_id"])
    body = {"symbol": a["symbol"], "side": a["side"], "order_type": a["order_type"],
            "price": a["price"], "qty": a["qty"] * 10, "time": a["ts"]}
    r = client.post("/me/claims", json=body, headers={"X-Customer-Id": a["customer_id"]})
    assert r.status_code == 201
    out = r.json()
    assert "review_score" not in out  # 손님 응답에는 점수 없음
    queue = client.get("/ops/claims/review", headers=ops).json()
    assert client.get("/ops/claims/review").status_code == 403
    return out, queue


def test_claim_scored_and_decision_unchanged(day, monkeypatch, fake_predictor):
    url = review.os.environ["REVIEW_SCORE_URL"]
    scored, q1 = _claim(day, monkeypatch, url)
    assert q1[0]["review_score"] == 0.91 and q1[0]["review_score_model"] == "claim-anomaly/7"
    assert set(fake_predictor[0]["instances"][0]) == set(FEATURES)
    down, q2 = _claim(day, monkeypatch, "")
    assert q2[0]["review_score"] is None
    for k in ("category", "diffs", "incident_id"):
        assert scored[k] == down[k]
    strip = lambda d: {k: v for k, v in d.items() if k not in ("id", "created_at", "offered_at")}  # noqa: E731
    assert strip(scored["decision"]) == strip(down["decision"])  # 점수는 보상 금액과 분리
