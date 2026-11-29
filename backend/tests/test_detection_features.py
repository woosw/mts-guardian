import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from mts_guardian.data_factory import ground_truth as gt
from mts_guardian.data_factory import telemetry as tm
from mts_guardian.detection.features import (
    FEATURES, add_features, build_baseline, coarsen, debounce, score)


def _day(tmp, seed):
    d = date(2026, 11, 27)
    folder = gt.write(gt.generate(d, seed, 800, 3), tmp, d, seed)
    inc = [json.loads(x) for x in open(folder / "incidents.jsonl", encoding="utf-8")]
    rows = tm.aggregate(tm.derive_events(folder, seed), inc)
    return coarsen(pd.DataFrame(rows).fillna("")), inc


@pytest.fixture(scope="module")
def days(tmp_path_factory):
    t = tmp_path_factory.mktemp("d")
    return [_day(t, s) for s in (1, 2, 3)]


def test_baseline_neutralizes_open_rush(days):
    base = build_baseline([days[0][0], days[1][0]])
    x = add_features(days[2][0], base)
    normal = x[x.label == ""]
    rush = normal[normal.tod < 9 * 60 + 10]
    assert abs(rush.req_ratio.median()) < 0.5  # 장 시작도 평소 대비로는 정상
    assert not x[FEATURES].isna().any().any()


def test_incident_rows_have_high_err_excess(days):
    base = build_baseline([days[0][0], days[1][0]])
    x = add_features(days[2][0], base)
    assert x[x.label != ""].err_excess.median() > 0.4


def test_debounce_requires_consecutive():
    df = pd.DataFrame({"minute": [f"2026-11-27T09:0{i}" for i in range(5)],
                       "feature": "order", "telecom": "KT"})
    raw = np.array([1, 0, 1, 1, 1])
    assert debounce(df, raw, 2).tolist() == [0, 0, 0, 1, 1]
    assert debounce(df, raw, 1).tolist() == raw.tolist()


def test_score_counts_false_alarm_episodes():
    df = pd.DataFrame({"minute": [f"2026-11-27T09:0{i}" for i in range(6)],
                       "feature": "order", "telecom": "KT",
                       "label": ["", "", "INC-1", "INC-1", "", ""]})
    inc = [{"incident_id": "INC-1", "start": "2026-11-27T09:02:00+09:00"}]
    r = score(df, np.array([1, 1, 0, 1, 0, 1]), inc)
    assert r["incident_recall"] == 1.0 and r["mttd_minutes_mean"] == 1.0
    assert r["false_alarms_per_day"] == 2.0
