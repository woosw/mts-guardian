"""하루치 합성 데이터 → 청구별 입력값 + 라벨 표.

라벨 `suspicious` = 정답 라벨이 false(거짓 청구). 착오(misremember)는 정직한 실수라 0으로 둔다
(금액은 어차피 기록 기준이라 착오는 손해가 없다). 착오 수량과 부풀린 수량이 겉보기에 비슷해서
완벽히 가를 수는 없다 — 이것이 이 문제의 실제 어려움이다.

생성기(ground_truth)에는 "같은 청구 반복"과 "기록보다 크게 부풀린 수량"이 없어서 여기서 주입한다
(backend 코드는 바꾸지 않음):
- duplicate: 진짜 청구를 같은 내용으로 한 번 더 낸다 (늦게 제출)
- inflated : 장애 실패 기록은 진짜지만 수량을 20~50배로 부풀린다 (착오는 2/5/10배)
"""
from __future__ import annotations

import copy
import random
from dataclasses import asdict
from datetime import date, datetime, timedelta

from mts_guardian.data_factory import ground_truth as gt

from claim_anomaly.features import FEATURES, claim_features, rule_score


def augment(claims: list[dict], rng: random.Random, dup_ratio: float = 0.04,
            inflate_ratio: float = 0.04) -> list[dict]:
    facts = [c for c in claims if c["truth_label"] == "fact"]
    out = [copy.deepcopy(c) for c in claims]
    by_id = {c["claim_id"]: c for c in out}
    n = len(claims)
    for i, src in enumerate(rng.sample(facts, k=min(len(facts), round(n * dup_ratio)))):
        d = copy.deepcopy(src)
        d["claim_id"] = f"CLD{i + 1:05d}"
        d["submitted_at"] = (datetime.fromisoformat(src["submitted_at"])
                             + timedelta(minutes=rng.randint(30, 600))).isoformat()
        d.update(truth_label="false", false_reason="duplicate", diffs=["duplicate"])
        out.append(d)
    rest = [c for c in facts if c["claim_id"] in by_id]
    for src in rng.sample(rest, k=min(len(rest), round(n * inflate_ratio))):
        c = by_id[src["claim_id"]]
        c["claimed"]["qty"] = c["claimed"]["qty"] * rng.choice([20, 30, 50])
        c.update(truth_label="false", false_reason="inflated", diffs=["qty"])
    rng.shuffle(out)
    return out


def day_rows(day: str, seed: int, customers: int = 5000, incidents: int = 4) -> list[dict]:
    d = date.fromisoformat(day)
    res = gt.generate(d, seed, customers, incidents)
    attempts = [asdict(a) for a in res["order_attempts"]]
    incs = [asdict(i) for i in res["incidents"]]
    claims = augment([asdict(c) for c in res["claims"]], random.Random(seed * 7919 + 1))
    by_cust: dict[str, list[dict]] = {}
    for a in attempts:
        by_cust.setdefault(a["customer_id"], []).append(a)
    claims_by_cust: dict[str, list[dict]] = {}
    for c in claims:
        claims_by_cust.setdefault(c["customer_id"], []).append(c)
    rows = []
    for c in claims:
        f = claim_features(c, by_cust.get(c["customer_id"], []), incs, claims_by_cust[c["customer_id"]])
        rows.append({"day": day, "seed": seed, "claim_id": c["claim_id"],
                     "truth_label": c["truth_label"], "false_reason": c.get("false_reason") or "",
                     "suspicious": int(c["truth_label"] == "false"), "rule_score": rule_score(f), **f})
    return rows


def split_rows(spec: str, customers: int = 5000, incidents: int = 4) -> list[dict]:
    """spec = "2026-11-02:11,2026-11-03:12" (날짜:시드 목록)."""
    rows = []
    for item in spec.split(","):
        day, seed = item.strip().split(":")
        rows += day_rows(day, int(seed), customers, incidents)
    return rows


__all__ = ["FEATURES", "augment", "day_rows", "split_rows"]
