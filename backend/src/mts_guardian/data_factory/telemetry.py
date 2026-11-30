"""텔레메트리 파생: 정답 사건 → 요청 단위 신호 → 1분 창 집계.

① 요청 단위 (telemetry_events.csv): 로그인·시세·주문 요청 한 건이 한 줄.
   - 주문 요청은 order_attempts 와 1:1 로 맞춘다 (장애 실패면 신호도 실패).
   - 주문 없이 시세만 보는 평소 트래픽을 더한다 (장 시작·마감에 몰림).
   - 장애 시간에 영향 범위(기능·OS·통신사)에 들면 실패하거나 느려진다.
   - 장애가 아니어도 손님 쪽 통신 문제(지하철 등)로 드물게 실패한다 (함정).
② 1분 창 집계 (telemetry_1m.csv): 분 × 기능 × 통신사 × OS × 앱 버전.
   요청량, 실패 수, 오류율, 응답 p50/p95, 실패 단계별 수, 정답 label(incident_id).

실행: python -m mts_guardian.data_factory.telemetry --in data/generated/20261127_seed42
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .ground_truth import CLOSE_MIN, OPEN_MIN, SESSION_LEN, TELECOMS, OS_LIST, severity

STAGES = ["dns", "connect", "tls", "http", "timeout"]
FEATURE_LIST = ["login", "quote", "order"]
APP_VERSIONS = ["5.2.0", "5.2.1", "5.3.0"]
# 원인별 실패 단계 분포: 통신사 문제는 네트워크 단계, 배포 문제는 HTTP 5xx, 외부 연동은 타임아웃
CAUSE_STAGES = {
    "telecom": (["dns", "connect", "timeout"], [0.3, 0.4, 0.3]),
    "deploy": (["http", "timeout"], [0.85, 0.15]),
    "external_api": (["timeout", "http"], [0.8, 0.2]),
    "unknown": (STAGES, [0.15, 0.2, 0.1, 0.3, 0.25]),
}
CUSTOMER_SIDE_FAIL = 0.005  # 손님 쪽 통신 문제 (장애 아님)


@dataclass
class Event:
    ts: str
    customer_id: str
    feature: str
    telecom: str
    os: str
    app_version: str
    ok: int
    stage: str  # ok / dns / connect / tls / http / timeout
    latency_ms: int
    attempt_id: str = ""


def _load(path: Path, name: str) -> list[dict]:
    with open(path / f"{name}.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _affected(inc: dict) -> list[str]:
    """실제로 실패하는 기능 (예전 형식 파일은 장애 기능 하나)."""
    return inc.get("affected_features") or [inc["feature"]]


def _minute(ts: str) -> int:
    t = datetime.fromisoformat(ts)
    return t.hour * 60 + t.minute


def _session_minute(rng: random.Random) -> int:
    """장 시작 직후와 마감 직전에 몰리는 접속 시각."""
    r = rng.random()
    if r < 0.25:
        return OPEN_MIN + int(rng.expovariate(1 / 8)) % 60
    if r < 0.35:
        return CLOSE_MIN - 1 - int(rng.expovariate(1 / 10)) % 40
    return OPEN_MIN + rng.randint(0, SESSION_LEN - 1)


class Deriver:
    def __init__(self, rng: random.Random, incidents: list[dict]):
        self.rng = rng
        self.incidents = [
            {**i, "_s": _minute(i["start"]), "_e": _minute(i["end"])} for i in incidents
        ]

    def hit(self, minute: int, feature: str, c: dict) -> dict | None:
        for i in self.incidents:
            if (i["_s"] <= minute < i["_e"] and feature in _affected(i)
                    and i["scope_os"] in ("all", c["os"])
                    and i["scope_telecom"] in ("all", c["telecom"])):
                return i
        return None

    @staticmethod
    def sev(inc: dict, minute: int) -> tuple[float, float]:
        """예전 형식 파일(유형 없음)은 outage 0.85 / 3배."""
        return severity(inc.get("kind", "outage"), inc.get("fail_prob", 0.85),
                        inc.get("slow_factor", 3.0), inc["_s"], inc["_e"], minute)

    def latency(self, base: float) -> int:
        return int(self.rng.lognormvariate(math.log(base), 0.35))

    def signal(self, ts: datetime, c: dict, feature: str, forced: str | None = None,
               attempt_id: str = "") -> Event:
        """forced: 'fail_incident' / 'ok' 이면 주문 기록과 결과를 맞춘다."""
        rng, minute = self.rng, ts.hour * 60 + ts.minute
        inc = self.hit(minute, feature, c)
        base = {"login": 180, "quote": 90, "order": 220}[feature]
        if forced == "ok":
            fail_inc = False
        elif forced == "fail_incident":
            fail_inc = True
        else:
            fail_inc = inc is not None and rng.random() < self.sev(inc, minute)[0]
        if fail_inc:
            cause = inc["root_cause"] if inc else "unknown"
            stages, w = CAUSE_STAGES[cause]
            stage = rng.choices(stages, w)[0]
            lat = 10000 if stage == "timeout" else self.latency(base * 6)
            return Event(ts.isoformat(), c["customer_id"], feature, c["telecom"], c["os"],
                         c["app_version"], 0, stage, lat, attempt_id)
        if forced is None and rng.random() < CUSTOMER_SIDE_FAIL:
            stage = rng.choice(["dns", "connect", "timeout"])
            return Event(ts.isoformat(), c["customer_id"], feature, c["telecom"], c["os"],
                         c["app_version"], 0, stage, 10000 if stage == "timeout" else
                         self.latency(base * 4), attempt_id)
        slow = self.sev(inc, minute)[1] if inc is not None else 1  # 장애 중 성공한 요청도 느리다
        return Event(ts.isoformat(), c["customer_id"], feature, c["telecom"], c["os"],
                     c["app_version"], 1, "ok", self.latency(base * slow), attempt_id)


def derive_events(gt_dir: Path, seed: int = 0, sessions_per_customer: float = 3.0) -> list[Event]:
    customers = {c["customer_id"]: c for c in _load(gt_dir, "customers")}
    attempts = _load(gt_dir, "order_attempts")
    incidents = _load(gt_dir, "incidents")
    day = datetime.fromisoformat(incidents[0]["start"]).replace(hour=0, minute=0, second=0)
    rng = random.Random(seed)
    d = Deriver(rng, incidents)
    events: list[Event] = []

    # 1) 주문 시도마다: 로그인 → 시세 조회 → 주문 (주문 결과는 기록과 일치)
    for a in attempts:
        c = customers[a["customer_id"]]
        t = datetime.fromisoformat(a["ts"])
        events.append(d.signal(t - timedelta(seconds=rng.randint(40, 120)), c, "login", "ok"))
        events.append(d.signal(t - timedelta(seconds=rng.randint(5, 35)), c, "quote"))
        forced = "fail_incident" if a["incident_id"] else "ok"  # 손님 원인 실패는 통신상 성공
        events.append(d.signal(t, c, "order", forced, a["attempt_id"]))

    # 2) 주문 없이 시세만 보는 평소 트래픽
    for c in customers.values():
        n = sum(1 for _ in range(int(sessions_per_customer * 2)) if rng.random() < 0.5)
        for _ in range(n):
            t = day + timedelta(minutes=_session_minute(rng), seconds=rng.randint(0, 59))
            login = d.signal(t, c, "login")
            events.append(login)
            if not login.ok:
                continue  # 로그인 실패면 더 못 함
            for k in range(rng.randint(2, 12)):
                tq = t + timedelta(seconds=20 + 25 * k + rng.randint(0, 15))
                if tq.hour * 60 + tq.minute >= CLOSE_MIN:
                    break
                events.append(d.signal(tq, c, "quote"))
    events.sort(key=lambda e: e.ts)
    return events


def _pct(xs: list[int], q: float) -> int:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def aggregate(events: list[Event], incidents: list[dict]) -> list[dict]:
    """분 × 기능 × 통신사 × OS × 앱 버전 집계. 빈 칸(요청 0)도 행을 만든다."""
    buckets: dict[tuple, list[Event]] = {}
    for e in events:
        buckets.setdefault((e.ts[:16], e.feature, e.telecom, e.os, e.app_version), []).append(e)
    day = events[0].ts[:10]
    incs = [{**i, "_s": _minute(i["start"]), "_e": _minute(i["end"])} for i in incidents]
    rows = []
    for m in range(OPEN_MIN, CLOSE_MIN):
        minute_key = f"{day}T{m // 60:02d}:{m % 60:02d}"
        for f in FEATURE_LIST:
            for tel in TELECOMS:
                for os_ in OS_LIST:
                    for ver in APP_VERSIONS:
                        evs = buckets.get((minute_key, f, tel, os_, ver), [])
                        fails = [e for e in evs if not e.ok]
                        lat = [e.latency_ms for e in evs]
                        label = next((i["incident_id"] for i in incs
                                      if i["_s"] <= m < i["_e"] and f in _affected(i)
                                      and i["scope_os"] in ("all", os_)
                                      and i["scope_telecom"] in ("all", tel)), "")
                        row = {"minute": minute_key, "feature": f, "telecom": tel, "os": os_,
                               "app_version": ver, "requests": len(evs), "failures": len(fails),
                               "error_rate": round(len(fails) / len(evs), 4) if evs else 0.0,
                               "p50_ms": _pct(lat, 0.5) if lat else 0,
                               "p95_ms": _pct(lat, 0.95) if lat else 0}
                        for s in STAGES:
                            row[f"fail_{s}"] = sum(e.stage == s for e in fails)
                        row["label_incident_id"] = label
                        rows.append(row)
    return rows


def _write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="텔레메트리 파생")
    ap.add_argument("--in", dest="gt", required=True, help="정답 사건 폴더")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    gt = Path(a.gt)
    events = derive_events(gt, a.seed)
    rows = aggregate(events, _load(gt, "incidents"))
    _write_csv(gt / "telemetry_events.csv", [e.__dict__ for e in events])
    _write_csv(gt / "telemetry_1m.csv", rows)
    labeled = sum(1 for r in rows if r["label_incident_id"])
    print(f"events={len(events)} rows_1m={len(rows)} labeled_rows={labeled} -> {gt}")


if __name__ == "__main__":
    main()
