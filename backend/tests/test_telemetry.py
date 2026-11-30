import json
from datetime import date
from pathlib import Path

import pytest

from mts_guardian.data_factory import ground_truth as gt
from mts_guardian.data_factory.telemetry import aggregate, derive_events

D = date(2026, 11, 27)


@pytest.fixture(scope="module")
def gt_dir(tmp_path_factory) -> Path:
    res = gt.generate(D, seed=7, n_customers=800, n_incidents=3)
    return gt.write(res, tmp_path_factory.mktemp("gt"), D, 7)


@pytest.fixture(scope="module")
def data(gt_dir):
    incidents = [json.loads(x) for x in open(gt_dir / "incidents.jsonl", encoding="utf-8")]
    attempts = [json.loads(x) for x in open(gt_dir / "order_attempts.jsonl", encoding="utf-8")]
    events = derive_events(gt_dir, seed=1)
    return incidents, attempts, events, aggregate(events, incidents)


def test_order_events_match_attempts(data):
    _, attempts, events, _ = data
    orders = {e.attempt_id: e for e in events if e.feature == "order"}
    assert len(orders) == len(attempts)
    for a in attempts:
        assert orders[a["attempt_id"]].ok == (0 if a["incident_id"] else 1)


def test_deterministic(gt_dir):
    a = derive_events(gt_dir, seed=1)
    b = derive_events(gt_dir, seed=1)
    assert [e.__dict__ for e in a] == [e.__dict__ for e in b]


def test_labeled_rows_have_higher_error_rate(data):
    incidents, _, _, rows = data
    outage = {i["incident_id"] for i in incidents if i["kind"] == "outage"}
    lab = [r for r in rows if r["label_incident_id"] in outage and r["requests"] >= 3]
    norm = [r for r in rows if not r["label_incident_id"] and r["requests"] >= 3]
    mean = lambda xs: sum(r["error_rate"] for r in xs) / len(xs)  # noqa: E731
    assert lab and norm
    assert mean(lab) > 0.5 > 0.05 > mean(norm)


def test_out_of_scope_segment_not_labeled(data):
    incidents, _, _, rows = data
    for i in incidents:
        if i["scope_telecom"] != "all":
            other = [r for r in rows if r["telecom"] != i["scope_telecom"]
                     and r["label_incident_id"] == i["incident_id"]]
            assert not other


def test_incident_failures_only_in_labeled_rows(data):
    """회귀: 로그인 장애 때 주문 실패가 라벨 없는 칸에 들어가 오경보로 세지던 버그."""
    _, attempts, _, rows = data
    assert any(a["incident_id"] for a in attempts)  # 장애 실패가 있어야 의미 있는 검사
    unlabeled_fail = [r for r in rows if not r["label_incident_id"] and r["feature"] == "order"
                      and r["failures"] >= 3]
    assert len(unlabeled_fail) <= 2


def test_partial_incident_fails_less_than_outage():
    res = gt.generate(D, seed=11, n_customers=1500, n_incidents=8)
    kinds = {i.kind for i in res["incidents"]}
    assert {"outage", "partial", "slowdown"} <= kinds
    rate = {}
    for k in ("outage", "partial"):
        ids = {i.incident_id for i in res["incidents"] if i.kind == k}
        incs = [i for i in res["incidents"] if i.kind == k]
        inside = [a for a in res["order_attempts"] for i in incs if a.incident_id == i.incident_id
                  or (a.incident_id is None and i.start <= a.ts < i.end and "order" in i.affected_features
                      and a.status == "filled")]
        rate[k] = sum(a.incident_id in ids for a in inside) / max(1, len(inside))
    assert rate["outage"] > 0.6 > 0.4 > rate["partial"]


def test_slowdown_ramps_up():
    s, e = 600, 630
    early = gt.severity("slowdown", 0.2, 6.0, s, e, s)
    late = gt.severity("slowdown", 0.2, 6.0, s, e, e - 1)
    assert early[0] < 0.02 and late[0] == pytest.approx(0.2)
    assert early[1] < 1.3 and late[1] == pytest.approx(6.0)


def test_grid_is_complete(data):
    _, _, _, rows = data
    assert len(rows) == 390 * 3 * 3 * 2 * 3
