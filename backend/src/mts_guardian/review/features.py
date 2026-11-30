"""청구 이상 점수 모델의 입력값 (claim-anomaly).

목적: 의심 청구에 0~1 점수를 매겨 **사람 검토 순서**만 정한다.
보상 금액은 계속 규칙 엔진(compensation)이 기록 기준으로 정한다. 이 점수는 금액에 쓰지 않는다.

입력값은 대조 결과(reconcile: category, diffs)와 주장·기록 차이, 같은 손님의 반복 청구에서 만든다.
백엔드가 청구를 저장할 때 같은 함수(`claim_features`)로 한 건씩 만들 수 있게 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import math
from datetime import datetime

from mts_guardian.compensation.reconcile import match_attempt, reconcile

CATEGORIES = ["incident_failure", "filled", "normal_reject", "outside_incident", "no_record"]
DIFF_KEYS = ["symbol", "side", "price", "qty", "time"]
DUP_WINDOW_MIN = 5  # 같은 손님·종목·방향, 주장 시각 5분 안이면 반복 청구로 본다

FEATURES = (
    [f"cat_{c}" for c in CATEGORIES]
    + [f"diff_{k}" for k in DIFF_KEYS]
    + ["n_diffs", "log_qty_ratio", "abs_log_qty_ratio", "price_dev_pct", "time_gap_min",
       "outside_min", "log_claimed_qty", "log_notional", "dup_same", "claims_by_customer",
       "submit_delay_min"]
)


def _t(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def outside_minutes(ts: str, incidents: list[dict]) -> float:
    """주장 시각이 가장 가까운 장애 구간에서 몇 분 벗어났는지 (구간 안이면 0)."""
    if not incidents:
        return 600.0
    t = _t(ts)
    best = math.inf
    for i in incidents:
        s, e = _t(i["start"]), _t(i["end"])
        if s <= t < e:
            return 0.0
        best = min(best, abs((t - s).total_seconds()), abs((t - e).total_seconds()))
    return round(best / 60, 2)


def history_counts(claim: dict, others: list[dict]) -> tuple[int, int]:
    """(같은 내용 반복 청구 수, 같은 손님의 이전 청구 수).

    저장 시점에 알 수 있는 것만 쓴다: 이 청구보다 **먼저 제출된** 청구만 센다
    (그래야 원래 청구가 아니라 나중에 낸 반복 청구만 표시된다). others 에 claim 자신이 있어도 된다.
    """
    c = claim["claimed"]
    ct = _t(c["time"])
    sub = claim.get("submitted_at")
    dup = same_cust = 0
    for o in others:
        if o["claim_id"] == claim["claim_id"] or o["customer_id"] != claim["customer_id"]:
            continue
        if sub and o.get("submitted_at") and _t(o["submitted_at"]) >= _t(sub):
            continue
        same_cust += 1
        oc = o["claimed"]
        if (oc.get("symbol") == c.get("symbol") and oc.get("side") == c.get("side")
                and abs((_t(oc["time"]) - ct).total_seconds()) <= DUP_WINDOW_MIN * 60):
            dup += 1
    return dup, same_cust


def claim_features(claim: dict, attempts: list[dict], incidents: list[dict],
                   others: list[dict] | None = None) -> dict:
    """청구 한 건의 입력값 dict (키 순서 = FEATURES).

    attempts: 같은 손님의 주문 시도(더 많아도 됨), incidents: 그날 장애, others: 그 손님의 기존 청구.
    """
    rec = reconcile(claim, attempts, incidents)
    a = match_attempt(claim, attempts) if rec.attempt_id else None
    c = claim["claimed"]
    f: dict = {f"cat_{k}": int(rec.category == k) for k in CATEGORIES}
    for k in DIFF_KEYS:
        f[f"diff_{k}"] = int(k in rec.diffs)
    f["n_diffs"] = len([d for d in rec.diffs if d != "no_record"])
    qty, price = float(c.get("qty") or 0), float(c.get("price") or 0)
    if a is not None:
        ratio = math.log(max(qty, 1) / max(a["qty"], 1))
        f["log_qty_ratio"] = round(ratio, 4)
        f["abs_log_qty_ratio"] = round(abs(ratio), 4)
        f["price_dev_pct"] = round(abs(price - a["price"]) / max(a["price"], 1) * 100, 4)
        f["time_gap_min"] = round(abs((_t(c["time"]) - _t(a["ts"])).total_seconds()) / 60, 2)
    else:
        f["log_qty_ratio"] = f["abs_log_qty_ratio"] = f["price_dev_pct"] = 0.0
        f["time_gap_min"] = 60.0  # 기록 없음: 허용 오차(45분)보다 크게
    f["outside_min"] = outside_minutes(c["time"], incidents)
    f["log_claimed_qty"] = round(math.log1p(qty), 4)
    f["log_notional"] = round(math.log1p(qty * price), 4)
    f["dup_same"], f["claims_by_customer"] = history_counts(claim, others or [])
    sub = claim.get("submitted_at")
    f["submit_delay_min"] = round((_t(sub) - _t(c["time"])).total_seconds() / 60, 1) if sub else 0.0
    return {k: f[k] for k in FEATURES}


def rule_score(f: dict) -> float:
    """기준선: 사람이 바로 떠올릴 단순 규칙 점수 (0~1)."""
    s = 0.5 * (1 - f["cat_incident_failure"]) + 0.1 * f["n_diffs"]
    s += 0.2 * (f["dup_same"] > 0) + 0.2 * (f["outside_min"] > 0)
    # 수량 비율: 기록 대비 배수가 클수록 의심 (log 3 ≈ 20배에서 최대). 생성기 경계에 맞춘 문턱은 쓰지 않는다
    s += 0.4 * min(1.0, f["abs_log_qty_ratio"] / 3)
    return min(1.0, s)
