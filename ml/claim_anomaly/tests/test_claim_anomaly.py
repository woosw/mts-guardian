import random

import numpy as np

from claim_anomaly.dataset import augment, day_rows
from claim_anomaly.features import FEATURES, claim_features, outside_minutes, rule_score
from claim_anomaly.train import metrics, precision_at_k

INC = [{"start": "2026-11-02T09:00:00+09:00", "end": "2026-11-02T09:20:00+09:00"}]
ATT = [{"attempt_id": "A1", "customer_id": "C1", "ts": "2026-11-02T09:05:10+09:00", "symbol": "005930",
        "side": "buy", "price": 70000, "qty": 10, "status": "failed", "error_code": "E1",
        "incident_id": "INC-1"}]


def _claim(cid="CL1", qty=10, time="2026-11-02T09:05:10+09:00", sub="2026-11-02T10:00:00+09:00"):
    return {"claim_id": cid, "customer_id": "C1", "submitted_at": sub,
            "claimed": {"symbol": "005930", "side": "buy", "price": 70000, "qty": qty, "time": time}}


def test_feature_keys_and_true_claim():
    f = claim_features(_claim(), ATT, INC)
    assert list(f) == FEATURES
    assert f["cat_incident_failure"] == 1 and f["n_diffs"] == 0 and f["outside_min"] == 0
    assert rule_score(f) == 0.0


def test_inflated_qty_and_outside_time():
    f = claim_features(_claim(qty=500), ATT, INC)
    assert f["diff_qty"] == 1 and f["log_qty_ratio"] > 3
    assert outside_minutes("2026-11-02T10:20:00+09:00", INC) == 60.0


def test_duplicate_counts_only_earlier_claims():
    first, again = _claim("CL1"), _claim("CL2", sub="2026-11-02T12:00:00+09:00")
    both = [first, again]
    assert claim_features(first, ATT, INC, both)["dup_same"] == 0
    assert claim_features(again, ATT, INC, both)["dup_same"] == 1


def test_no_record():
    f = claim_features({**_claim(), "customer_id": "C9"}, ATT, INC)
    assert f["cat_no_record"] == 1 and rule_score(f) >= 0.5


def test_augment_adds_labelled_false():
    claims = [{**_claim(f"CL{i}"), "truth_label": "fact", "false_reason": None, "diffs": []}
              for i in range(100)]
    out = augment(claims, random.Random(0))
    reasons = [c["false_reason"] for c in out if c["truth_label"] == "false"]
    assert reasons.count("duplicate") == 4 and reasons.count("inflated") == 4
    assert len(out) == 104


def test_day_rows_small():
    rows = day_rows("2026-11-02", 11, customers=600, incidents=2)
    assert rows and all(r["suspicious"] in (0, 1) for r in rows)
    assert {r["day"] for r in rows} == {"2026-11-02"}


def test_metrics():
    y, s = np.array([1, 0, 1, 0]), np.array([0.9, 0.8, 0.7, 0.1])
    assert precision_at_k(y, s, 2) == 0.5
    assert 0 < metrics(y, s)["pr_auc"] <= 1
