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
    _, _, _, rows = data
    lab = [r for r in rows if r["label_incident_id"] and r["requests"] >= 3]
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


def test_grid_is_complete(data):
    _, _, _, rows = data
    assert len(rows) == 390 * 3 * 3 * 2 * 3
