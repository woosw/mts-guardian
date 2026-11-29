"""정답 사건 폴더 → DB 적재 (개발·시연용 시드).

장애는 '선언됐지만 아직 종료 안 됨' 상태로 넣을 수도 있다(--open). 그러면 시연에서
API로 종료 → 워커가 보상 제안하는 흐름을 그대로 보여 줄 수 있다.
실행: python -m mts_guardian.loader data/generated/20261127_seed42 [--open]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .db.models import Base, Customer, Incident, OrderAttempt, Price
from .db.session import Database


def _read(p: Path) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load(db: Database, folder: Path, leave_open: bool = False, attempts: bool = True) -> dict:
    Base.metadata.create_all(db.engine)  # 개발 편의. 운영 스키마는 alembic
    with db.Session() as s:
        cust = [Customer(**{k: r[k] for k in ("customer_id", "name", "account_no", "os", "telecom",
                                              "app_version")}) for r in _read(folder / "customers.jsonl")]
        incs = [Incident(incident_id=r["incident_id"], start=r["start"],
                         end=None if leave_open else r["end"], feature=r["feature"],
                         scope_os=r["scope_os"], scope_telecom=r["scope_telecom"],
                         status="open" if leave_open else "closed", note=r["note"])
                for r in _read(folder / "incidents.jsonl")]
        cols = {c.key for c in OrderAttempt.__table__.columns}
        atts = [OrderAttempt(**{k: v for k, v in r.items() if k in cols})
                for r in _read(folder / "order_attempts.jsonl")] if attempts else []
        prices = [Price(**r) for r in _read(folder / "prices.jsonl")]
        for group in (cust, incs, atts, prices):
            s.add_all(group)
            s.flush()
        s.commit()
    return {"customers": len(cust), "incidents": len(incs), "order_attempts": len(atts),
            "prices": len(prices)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--open", action="store_true", help="장애를 종료 전 상태로 적재")
    ap.add_argument("--no-attempts", action="store_true",
                    help="주문 시도는 넣지 않음 (Kafka replay → 워커가 적재하는 시연용)")
    a = ap.parse_args()
    print(load(Database(), Path(a.folder), a.open, not a.no_attempts))


if __name__ == "__main__":
    main()
