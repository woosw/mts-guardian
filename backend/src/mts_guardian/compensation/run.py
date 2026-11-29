"""정답 사건 폴더에 대조 + 규칙 엔진을 돌리고, 정답 라벨과 비교한다.

실행: python -m mts_guardian.compensation.run data/generated/20261127_seed42
출력: 같은 폴더에 reconciliations.jsonl, decisions.jsonl, compensation_summary.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .reconcile import reconcile
from .rules import CURRENT, PriceBook, decide


def _read(p: Path) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(folder: Path, version: str = CURRENT) -> dict:
    attempts = _read(folder / "order_attempts.jsonl")
    incidents = _read(folder / "incidents.jsonl")
    claims = _read(folder / "claims.jsonl")
    prices = PriceBook.from_rows(_read(folder / "prices.jsonl"))
    inc_by_id = {i["incident_id"]: i for i in incidents}

    recs = [reconcile(c, attempts, incidents) for c in claims]
    # 보상 단위는 (손님, 장애). 대조로 장애 실패가 확인된 쌍만 계산한다.
    pairs = sorted({(c["customer_id"], r.incident_id) for c, r in zip(claims, recs)
                    if r.category == "incident_failure"})
    decisions = [decide(cid, inc_by_id[iid], attempts, prices, version=version) for cid, iid in pairs]
    paid = {(d.customer_id, d.incident_id): d.amount for d in decisions}

    # 정답과 비교: 거짓 청구가 돈을 받았나, 사실·착오 청구가 대상에서 빠졌나
    conf: dict[str, dict[str, int]] = {}
    false_paid = 0
    for c, r in zip(claims, recs):
        conf.setdefault(c["truth_label"], {}).setdefault(r.category, 0)
        conf[c["truth_label"]][r.category] += 1
        if c["truth_label"] == "false" and paid.get((c["customer_id"], r.incident_id), 0) > 0:
            false_paid += 1
    summary = {
        "rule_version": version, "claims": len(claims), "decisions": len(decisions),
        "total_amount": sum(d.amount for d in decisions),
        "capped": sum(d.capped for d in decisions),
        "label_x_category": conf, "false_claims_paid": false_paid,
    }
    with open(folder / "reconciliations.jsonl", "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")
    with open(folder / "decisions.jsonl", "w", encoding="utf-8") as f:
        for d in decisions:
            f.write(json.dumps(asdict(d), ensure_ascii=False) + "\n")
    (folder / "compensation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="보상 대조·규칙 엔진 실행")
    ap.add_argument("folder")
    ap.add_argument("--rules", default=CURRENT)
    a = ap.parse_args()
    print(json.dumps(run(Path(a.folder), a.rules), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
