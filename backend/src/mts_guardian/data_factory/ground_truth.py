"""정답 사건 생성기 (데이터 공장의 출발점).

먼저 '실제로 일어난 일'(정답)을 만들고, 나머지 데이터(로그, 화면 캡처, 손님 말, 민원,
에이전트 시나리오)는 모두 이 정답에서 파생한다. 그래서 평가 라벨이 구조상 확정된다.

만드는 것 (하루치, seed 고정이면 항상 같은 결과):
- incidents:      장애 (시작·끝, 영향 기능, 영향 구분, 정답 원인)
- customers:      가짜 손님 (형식만 맞는 가짜 계좌번호)
- prices:         종목별 1분 가격 (합성)
- order_attempts: 손님 주문 시도와 실제 결과 (장애 때문인 실패 / 손님 원인 실패 / 성공)
- claims:         보상 청구 = 손님이 주장한 내용 + 정답(사실 / 착오 / 거짓)

외부 라이브러리 없이 표준 라이브러리만 쓴다.
실행: python -m mts_guardian.data_factory.ground_truth --date 2026-11-27 --seed 42 --out data/generated
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

SCHEMA_VERSION = "2"  # 2: 장애 유형(kind)·실패 확률·지연 배수 추가
KST = timezone(timedelta(hours=9))
OPEN_MIN, CLOSE_MIN = 9 * 60, 15 * 60 + 30  # 09:00 ~ 15:30
SESSION_LEN = CLOSE_MIN - OPEN_MIN  # 390분

# 종목: 이름, 손님이 쓰는 별칭, 합성 기준가 (실제 시세 아님)
SYMBOLS = [
    ("005930", "삼성전자", ["삼전", "삼성"], 71000),
    ("000660", "SK하이닉스", ["하이닉스", "닉스"], 182000),
    ("035420", "NAVER", ["네이버"], 198000),
    ("035720", "카카오", ["카카오"], 41000),
    ("005380", "현대차", ["현차", "현대자동차"], 236000),
    ("051910", "LG화학", ["엘지화학"], 318000),
    ("068270", "셀트리온", ["셀트"], 176000),
    ("105560", "KB금융", ["국민은행", "KB"], 89000),
]
OS_LIST = ["android", "ios"]
TELECOMS = ["SKT", "KT", "LGU+"]
FEATURES = {  # 영향 기능 → 장애 에러 코드, 화면 문구
    "login": ("E-LOGIN-503", "로그인 서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."),
    "order": ("E-ORDER-504", "주문 처리 시간이 초과되었습니다. 주문 내역을 확인해 주세요."),
    "quote": ("E-QUOTE-TIMEOUT", "시세 정보를 불러오지 못했습니다."),
}
AFFECTS = {"login": ["login", "order"], "order": ["order"], "quote": ["quote"]}
CUSTOMER_ERRORS = [  # 손님 원인 실패 (보상 대상 아님)
    ("E-BAL-INSUFFICIENT", "주문 가능 금액이 부족합니다."),
    ("E-PRICE-LIMIT", "주문 가격이 가격 제한폭을 벗어났습니다."),
]
ROOT_CAUSES = ["deploy", "telecom", "external_api", "unknown"]
LAST = "김이박최정강조윤장임한오서신권황안송류홍"
FIRST = ["민준", "서연", "도윤", "지우", "하준", "서윤", "은우", "지민", "현우", "수아", "준호", "예린"]


@dataclass
class Incident:
    incident_id: str
    start: str
    end: str
    feature: str
    error_code: str
    scope_os: str  # android / ios / all
    scope_telecom: str  # SKT / KT / LGU+ / all
    root_cause: str
    secondary_cause: str | None  # 복합 원인일 때만
    note: str
    # 실제로 실패하는 기능. 로그인이 안 되면 주문도 못 한다. 시세 장애는 주문 자체는 된다.
    # 주문 실패(정답 사건)와 텔레메트리 라벨이 이 필드 하나를 같이 쓴다.
    affected_features: list[str] = field(default_factory=list)
    # 장애 유형: outage(거의 다 실패) / partial(일부만 실패) / slowdown(서서히 느려지다 실패 시작)
    kind: str = "outage"
    fail_prob: float = 0.85  # 최대 실패 확률 (slowdown 은 끝 무렵에 이 값에 닿는다)
    slow_factor: float = 3.0  # 최대 응답 지연 배수 (성공한 요청 기준)


# 유형별 (가중치, 실패 확률 범위, 지연 배수 범위)
KINDS = {
    "outage": (0.4, (0.85, 0.85), (3.0, 3.0)),
    "partial": (0.3, (0.10, 0.30), (1.3, 1.8)),
    "slowdown": (0.3, (0.08, 0.20), (4.0, 8.0)),
}


def severity(kind: str, fail_prob: float, slow_factor: float, s: int, e: int, minute: int
             ) -> tuple[float, float]:
    """minute 시점의 (실패 확률, 지연 배수). slowdown 은 시작부터 끝까지 선형으로 커진다.
    정답 사건과 텔레메트리가 같은 함수를 써서 서로 어긋나지 않는다."""
    if kind != "slowdown":
        return fail_prob, slow_factor
    r = (minute - s + 1) / max(1, e - s)
    return fail_prob * r, 1 + (slow_factor - 1) * r


@dataclass
class Customer:
    customer_id: str
    name: str
    account_no: str  # 형식만 맞는 가짜 (999- 로 시작)
    os: str
    telecom: str
    app_version: str


@dataclass
class OrderAttempt:
    attempt_id: str
    customer_id: str
    ts: str
    symbol: str
    side: str  # buy / sell
    order_type: str  # limit / market
    price: int
    qty: int
    status: str  # filled / failed
    error_code: str | None
    error_text: str | None
    incident_id: str | None  # 장애 때문에 실패했으면 그 장애


@dataclass
class Claim:
    claim_id: str
    customer_id: str
    submitted_at: str
    claimed: dict  # 손님이 주장한 내용 (종목, 매수·매도, 가격, 수량, 시각, 에러 문구)
    truth_label: str  # fact / misremember / false
    truth_attempt_id: str | None  # 주장과 연결되는 실제 주문 시도
    truth_incident_id: str | None
    diffs: list[str] = field(default_factory=list)  # 착오·거짓일 때 틀린 항목
    false_reason: str | None = None  # no_attempt / outside_incident / actually_filled / customer_error


def _ts(d: date, minute: int, second: int = 0) -> str:
    return datetime(d.year, d.month, d.day, minute // 60, minute % 60, second, tzinfo=KST).isoformat()


def _minute_of(ts: str) -> int:
    t = datetime.fromisoformat(ts)
    return t.hour * 60 + t.minute


def _tick(price: int) -> int:
    """호가 단위 (단순화)."""
    return 50 if price < 50000 else 100 if price < 200000 else 500


def make_prices(rng: random.Random, d: date) -> dict[str, list[int]]:
    """종목별 1분 종가 (랜덤 워크, 호가 단위로 반올림)."""
    out: dict[str, list[int]] = {}
    for code, _, _, base in SYMBOLS:
        p, series = float(base), []
        for _ in range(SESSION_LEN):
            p *= 1 + rng.gauss(0, 0.0015)
            t = _tick(int(p))
            series.append(int(round(p / t) * t))
        out[code] = series
    return out


def make_incidents(rng: random.Random, d: date, n: int) -> list[Incident]:
    """겹치지 않는 장애 n건. 첫 건은 장 시작 직후(주문 몰림)에 둔다."""
    incidents, used = [], []
    for i in range(n):
        for _ in range(100):
            start = OPEN_MIN + (rng.randint(0, 10) if i == 0 else rng.randint(20, SESSION_LEN - 45))
            dur = rng.randint(5, 40)
            if all(start + dur + 10 < s or start > e + 10 for s, e in used):
                break
        used.append((start, start + dur))
        feature = "order" if i == 0 else rng.choice(list(FEATURES))
        cause = rng.choice(ROOT_CAUSES)
        secondary = rng.choice([c for c in ROOT_CAUSES if c not in (cause, "unknown")]) if (
            cause != "unknown" and rng.random() < 0.2) else None
        scope_telecom = rng.choice(TELECOMS) if cause == "telecom" else "all"
        scope_os = rng.choice(OS_LIST) if cause == "deploy" and rng.random() < 0.6 else "all"
        note = {
            "deploy": "직전 앱/서버 배포 이후 오류 증가",
            "telecom": f"{scope_telecom} 망 구간 지연",
            "external_api": "외부 시세·주문 연동 응답 지연",
            "unknown": "원인 특정 불가 (단서 부족)",
        }[cause]
        kind = "outage" if i == 0 else rng.choices(list(KINDS), [v[0] for v in KINDS.values()])[0]
        _, (f_lo, f_hi), (s_lo, s_hi) = KINDS[kind]
        if kind == "slowdown":  # 서서히 나빠지는 장애는 길다
            dur = max(dur, 25)
            while any(not (start + dur + 10 < s or start > e + 10) for s, e in used[:-1]):
                dur -= 1
            used[-1] = (start, start + dur)
        incidents.append(Incident(
            incident_id=f"INC-{d:%Y%m%d}-{i + 1:02d}",
            start=_ts(d, start), end=_ts(d, start + dur), feature=feature,
            error_code=FEATURES[feature][0], scope_os=scope_os, scope_telecom=scope_telecom,
            root_cause=cause, secondary_cause=secondary, note=note,
            affected_features=AFFECTS[feature], kind=kind,
            fail_prob=round(rng.uniform(f_lo, f_hi), 3), slow_factor=round(rng.uniform(s_lo, s_hi), 2),
        ))
    return sorted(incidents, key=lambda x: x.start)


def make_customers(rng: random.Random, n: int) -> list[Customer]:
    out = []
    for i in range(n):
        os_ = rng.choice(OS_LIST)
        out.append(Customer(
            customer_id=f"C{i + 1:06d}",
            name=rng.choice(LAST) + rng.choice(FIRST),
            account_no=f"999-{rng.randint(10, 99)}-{rng.randint(100000, 999999)}",
            os=os_, telecom=rng.choice(TELECOMS),
            app_version=rng.choice(["5.2.0", "5.2.1", "5.3.0"]),
        ))
    return out


def _affects(inc: Incident, c: Customer) -> bool:
    return inc.scope_os in ("all", c.os) and inc.scope_telecom in ("all", c.telecom)


def make_attempts(rng: random.Random, d: date, customers: list[Customer], incidents: list[Incident],
                  prices: dict[str, list[int]]) -> list[OrderAttempt]:
    """손님별 주문 시도. 장 시작 직후와 장애 시간대에 시도가 몰린다."""
    windows = [(_minute_of(i.start), _minute_of(i.end), i) for i in incidents]
    out, k = [], 0
    for c in customers:
        for _ in range(rng.choice([0, 1, 1, 2, 3])):
            r = rng.random()
            if r < 0.3:
                minute = OPEN_MIN + rng.randint(0, 15)
            elif r < 0.55:
                s, e, _ = rng.choice(windows)
                minute = rng.randint(s, e - 1)
            else:
                minute = OPEN_MIN + rng.randint(0, SESSION_LEN - 1)
            code, _, _, _ = rng.choice(SYMBOLS)
            px = prices[code][minute - OPEN_MIN]
            order_type = rng.choice(["limit", "limit", "market"])
            price = px if order_type == "market" else px + _tick(px) * rng.randint(-3, 3)
            qty = rng.choice([1, 2, 3, 5, 10, 10, 20, 50, 100])
            hit = next((inc for s, e, inc in windows if s <= minute < e and _affects(inc, c)
                        and "order" in inc.affected_features), None)
            status, err, txt, inc_id = "filled", None, None, None
            p_fail = severity(hit.kind, hit.fail_prob, hit.slow_factor, _minute_of(hit.start),
                              _minute_of(hit.end), minute)[0] if hit is not None else 0.0
            if hit is not None and rng.random() < p_fail:
                status, err, txt, inc_id = "failed", hit.error_code, FEATURES[hit.feature][1], hit.incident_id
            elif rng.random() < 0.04:
                err, txt = rng.choice(CUSTOMER_ERRORS)
                status = "failed"
            k += 1
            out.append(OrderAttempt(
                attempt_id=f"A{k:07d}", customer_id=c.customer_id, ts=_ts(d, minute, rng.randint(0, 59)),
                symbol=code, side=rng.choice(["buy", "sell"]), order_type=order_type, price=price,
                qty=qty, status=status, error_code=err, error_text=txt, incident_id=inc_id,
            ))
    return sorted(out, key=lambda a: a.ts)


def _claimed_from(a: OrderAttempt) -> dict:
    return {"symbol": a.symbol, "side": a.side, "order_type": a.order_type, "price": a.price,
            "qty": a.qty, "time": a.ts, "error_text": a.error_text}


def _misremember(rng: random.Random, claimed: dict, a: OrderAttempt) -> list[str]:
    """한두 항목을 손님이 잘못 기억한 것처럼 바꾼다."""
    diffs = rng.sample(["qty", "time", "price", "symbol"], k=rng.choice([1, 1, 2]))
    for f in diffs:
        if f == "qty":
            claimed["qty"] = a.qty * rng.choice([2, 5, 10]) if a.qty < 50 else a.qty // 2
        elif f == "time":
            t = datetime.fromisoformat(a.ts) + timedelta(minutes=rng.choice([-25, -12, 12, 25, 40]))
            claimed["time"] = t.isoformat()
        elif f == "price":
            claimed["price"] = a.price + _tick(a.price) * rng.choice([-20, -10, 10, 20])
        elif f == "symbol":
            claimed["symbol"] = rng.choice([s[0] for s in SYMBOLS if s[0] != a.symbol])
    return sorted(diffs)


def make_claims(rng: random.Random, d: date, customers: list[Customer], attempts: list[OrderAttempt],
                incidents: list[Incident], prices: dict[str, list[int]],
                false_ratio: float = 0.12, misremember_ratio: float = 0.13) -> list[Claim]:
    """장애로 실패한 손님 일부가 청구한다. 착오·거짓 청구를 일정 비율 섞는다."""
    by_cust: dict[str, list[OrderAttempt]] = {}
    for a in attempts:
        by_cust.setdefault(a.customer_id, []).append(a)
    claims: list[Claim] = []
    inc_failed = [a for a in attempts if a.incident_id]
    for a in inc_failed:
        if rng.random() > 0.35:  # 실패한 손님이 모두 청구하지는 않는다
            continue
        claimed = _claimed_from(a)
        if rng.random() < misremember_ratio / (1 - false_ratio):
            label, diffs = "misremember", _misremember(rng, claimed, a)
        else:
            label, diffs = "fact", []
        claims.append(Claim("", a.customer_id, "", claimed, label, a.attempt_id, a.incident_id, diffs))

    n_false = round(len(claims) * false_ratio / (1 - false_ratio))
    reasons = ["no_attempt", "outside_incident", "actually_filled", "customer_error"]
    pool = {
        "actually_filled": [a for a in attempts if a.status == "filled"],
        "customer_error": [a for a in attempts if a.status == "failed" and not a.incident_id],
    }
    no_attempt_custs = [c for c in customers if c.customer_id not in by_cust]
    inc = incidents[0]
    for i in range(n_false):
        reason = reasons[i % len(reasons)]
        if reason in pool and pool[reason]:
            a = rng.choice(pool[reason])
            claimed = _claimed_from(a)
            claimed["error_text"] = FEATURES["order"][1]  # 장애 문구를 봤다고 주장
            claims.append(Claim("", a.customer_id, "", claimed, "false", a.attempt_id, None,
                                ["status"], reason))
            continue
        # 주문 시도 자체가 없거나, 장애 시간이 아닌 때를 주장
        c = rng.choice(no_attempt_custs or customers)
        if reason == "outside_incident":
            minute = _minute_of(inc.end) + rng.randint(30, 90)
        else:
            minute = rng.randint(_minute_of(inc.start), _minute_of(inc.end) - 1)
        minute = min(minute, CLOSE_MIN - 1)
        code = rng.choice(SYMBOLS)[0]
        claimed = {"symbol": code, "side": "buy", "order_type": "market",
                   "price": prices[code][minute - OPEN_MIN], "qty": rng.choice([10, 50, 100]),
                   "time": _ts(d, minute), "error_text": FEATURES["order"][1]}
        claims.append(Claim("", c.customer_id, "", claimed, "false", None, None, ["no_record"],
                            "no_attempt" if reason == "no_attempt" else "outside_incident"))

    rng.shuffle(claims)
    for i, cl in enumerate(claims):
        cl.claim_id = f"CL{i + 1:06d}"
        t = datetime.fromisoformat(cl.claimed["time"]) + timedelta(minutes=rng.randint(10, 300))
        cl.submitted_at = t.isoformat()
    return claims


def generate(d: date, seed: int, n_customers: int = 2000, n_incidents: int = 3) -> dict:
    rng = random.Random(seed)
    prices = make_prices(rng, d)
    incidents = make_incidents(rng, d, n_incidents)
    customers = make_customers(rng, n_customers)
    attempts = make_attempts(rng, d, customers, incidents, prices)
    claims = make_claims(rng, d, customers, attempts, incidents, prices)
    return {"prices": prices, "incidents": incidents, "customers": customers,
            "order_attempts": attempts, "claims": claims}


def write(result: dict, out_dir: Path, d: date, seed: int) -> Path:
    target = out_dir / f"{d:%Y%m%d}_seed{seed}"
    target.mkdir(parents=True, exist_ok=True)
    for name in ("incidents", "customers", "order_attempts", "claims"):
        with open(target / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for row in result[name]:
                f.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
    with open(target / "prices.jsonl", "w", encoding="utf-8") as f:
        for code, series in result["prices"].items():
            for m, p in enumerate(series):
                f.write(json.dumps({"symbol": code, "ts": _ts(d, OPEN_MIN + m), "close": p}) + "\n")
    labels: dict[str, int] = {}
    for c in result["claims"]:
        labels[c.truth_label] = labels.get(c.truth_label, 0) + 1
    manifest = {
        "schema_version": SCHEMA_VERSION, "date": d.isoformat(), "seed": seed,
        "counts": {k: len(v) for k, v in result.items()},
        "claim_labels": labels,
        "symbols": {s[0]: {"name": s[1], "aliases": s[2]} for s in SYMBOLS},
    }
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="정답 사건 생성기")
    ap.add_argument("--date", default="2026-11-27")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--customers", type=int, default=2000)
    ap.add_argument("--incidents", type=int, default=3)
    ap.add_argument("--out", default="data/generated")
    a = ap.parse_args()
    d = date.fromisoformat(a.date)
    res = generate(d, a.seed, a.customers, a.incidents)
    path = write(res, Path(a.out), d, a.seed)
    print(json.loads((path / "manifest.json").read_text(encoding="utf-8"))["counts"], "->", path)


if __name__ == "__main__":
    main()
