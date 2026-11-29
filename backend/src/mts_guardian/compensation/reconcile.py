"""청구 ↔ 기록 대조.

손님이 주장한 내용(claimed)을 서버 쪽 기록(주문 시도·장애)과 맞춰 보고 분류한다.
보상 계산은 **손님 주장이 아니라 기록 값**으로 한다. 주장과 기록이 다른 항목은 diffs로 남긴다.

분류 (설계 1-2절 ④):
- incident_failure : 장애 구간에 장애 때문에 실패한 시도가 있다 → 규칙 엔진으로
- filled           : 실제로는 체결됐다 (보상 없음)
- normal_reject    : 손님 원인 정상 거부 (잔고 부족, 가격 제한폭 등)
- outside_incident : 기록은 있지만 장애 구간 밖이다
- no_record        : 맞는 주문 시도 기록이 없다
표준 라이브러리만 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

TIME_TOLERANCE_MIN = 45  # 손님이 기억하는 시각 오차 허용 (착오 청구를 기록으로 연결)


@dataclass
class Reconciliation:
    claim_id: str
    category: str
    attempt_id: str | None
    incident_id: str | None
    diffs: list[str] = field(default_factory=list)  # 주장과 기록이 다른 항목


def _t(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _diffs(claimed: dict, a: dict) -> list[str]:
    out = [k for k in ("symbol", "side", "price", "qty") if claimed.get(k) != a.get(k)]
    if abs((_t(claimed["time"]) - _t(a["ts"])).total_seconds()) > 120:
        out.append("time")
    return sorted(out)


def match_attempt(claim: dict, attempts: list[dict]) -> dict | None:
    """같은 손님의 시도 중 주장과 가장 가까운 것. 종목·방향 일치를 우선하고, 시각 차이로 고른다."""
    claimed = claim["claimed"]
    ct = _t(claimed["time"])
    best, best_key = None, None
    for a in attempts:
        if a["customer_id"] != claim["customer_id"]:
            continue
        gap = abs((_t(a["ts"]) - ct).total_seconds()) / 60
        if gap > TIME_TOLERANCE_MIN:
            continue
        mismatch = (a["symbol"] != claimed.get("symbol")) + (a["side"] != claimed.get("side"))
        key = (mismatch, gap)
        if best_key is None or key < best_key:
            best, best_key = a, key
    return best


def reconcile(claim: dict, attempts: list[dict], incidents: list[dict]) -> Reconciliation:
    a = match_attempt(claim, attempts)
    if a is None:
        return Reconciliation(claim["claim_id"], "no_record", None, None, ["no_record"])
    diffs = _diffs(claim["claimed"], a)
    if a["status"] == "filled":
        cat = "filled"
    elif a.get("incident_id"):
        cat = "incident_failure"
    else:
        in_window = any(_t(i["start"]) <= _t(a["ts"]) < _t(i["end"]) for i in incidents)
        cat = "normal_reject" if in_window or a.get("error_code") else "outside_incident"
    return Reconciliation(claim["claim_id"], cat, a["attempt_id"], a.get("incident_id"), diffs)
