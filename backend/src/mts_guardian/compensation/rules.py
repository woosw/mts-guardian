"""보상 규칙 엔진 (결정론적, 버전 관리). 설계 4-1절.

규칙 v1:
1. 장애로 실패한 시도만 대상 (기록 대조 결과 incident_failure)
2. 손님·장애·종목마다 **첫 시도 1건만** 인정. 같은 장애 중 반대 방향 시도가 있으면 수량을 상쇄한다
   (매수·매도를 다 눌러 두고 유리한 쪽만 청구하는 '공짜 옵션' 차단)
3. 당시 매수 가능 금액·보유 수량 안에서만 인정 (정보가 없으면 검사 생략하고 notes에 남김)
4. 당시 시세로 체결될 수 있었던 가격만 인정
   - 시장가: 그 분 종가에 체결된 것으로 본다
   - 지정가 매수: 지정가 ≥ 그 분 종가일 때만, 체결가 = 종가 / 지정가 매도: 지정가 ≤ 종가일 때만
5. 기준가격 = 복구 후 첫 거래 가능 가격(장애 끝 분의 종가)
   손해 = 매수: (기준가 − 체결가) × 수량, 매도: (체결가 − 기준가) × 수량. 음수면 0 (이득은 돌려받지 않음)
6. 손님·장애당 상한

모든 금액은 정수 원. 판정마다 rule_version을 남겨, 규칙이 바뀌어도 과거 판정을 재현할 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class RuleSet:
    version: str
    cap_per_incident: int  # 손님·장애당 상한 (원)


RULES = {
    "v1": RuleSet(version="v1", cap_per_incident=1_000_000),
}
CURRENT = "v1"


@dataclass
class LineItem:
    attempt_id: str
    symbol: str
    side: str
    qty: int
    fill_price: int
    ref_price: int
    amount: int
    reason: str  # accepted / not_first / offset / not_executable / over_balance / over_holding


@dataclass
class Decision:
    customer_id: str
    incident_id: str
    rule_version: str
    amount: int
    capped: bool
    items: list[LineItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _minute_index(ts: str, open_min: int = 9 * 60) -> int:
    t = datetime.fromisoformat(ts)
    return t.hour * 60 + t.minute - open_min


class PriceBook:
    """종목별 1분 종가. prices.jsonl 행({symbol, ts, close}) 또는 {symbol: [종가...]}로 만든다."""

    def __init__(self, series: dict[str, list[int]]):
        self.series = series

    @classmethod
    def from_rows(cls, rows: list[dict]) -> "PriceBook":
        out: dict[str, list[int]] = {}
        for r in sorted(rows, key=lambda r: (r["symbol"], r["ts"])):
            out.setdefault(r["symbol"], []).append(int(r["close"]))
        return cls(out)

    def close_at(self, symbol: str, ts: str) -> int:
        s = self.series[symbol]
        return s[max(0, min(_minute_index(ts), len(s) - 1))]


def _executable(a: dict, close: int) -> int | None:
    """체결 가능했으면 체결가, 아니면 None."""
    if a["order_type"] == "market":
        return close
    if a["side"] == "buy":
        return close if a["price"] >= close else None
    return close if a["price"] <= close else None


def decide(customer_id: str, incident: dict, attempts: list[dict], prices: PriceBook,
           buying_power: int | None = None, holdings: dict[str, int] | None = None,
           version: str = CURRENT) -> Decision:
    """한 손님·한 장애의 보상. attempts는 기록 대조에서 incident_failure로 확인된 이 손님의 시도들."""
    rules = RULES[version]
    dec = Decision(customer_id, incident["incident_id"], rules.version, 0, False)
    if buying_power is None:
        dec.notes.append("buying_power_unchecked")
    if holdings is None:
        dec.notes.append("holdings_unchecked")
    own = sorted((a for a in attempts if a["customer_id"] == customer_id
                  and a.get("incident_id") == incident["incident_id"]), key=lambda a: a["ts"])
    ref_ts = incident["end"]
    by_symbol: dict[str, list[dict]] = {}
    for a in own:
        by_symbol.setdefault(a["symbol"], []).append(a)

    remaining_bp = buying_power
    total = 0
    for symbol in sorted(by_symbol):
        seq = by_symbol[symbol]
        first = seq[0]
        ref = prices.close_at(symbol, ref_ts)
        for a in seq[1:]:
            reason = "offset" if a["side"] != first["side"] else "not_first"
            dec.items.append(LineItem(a["attempt_id"], symbol, a["side"], a["qty"], 0, ref, 0, reason))
        # 첫 시도 이후 반대 방향 시도 중 첫 건만큼 수량 상쇄
        opp = next((a for a in seq[1:] if a["side"] != first["side"]), None)
        qty = max(0, first["qty"] - (opp["qty"] if opp else 0))
        fill = _executable(first, prices.close_at(symbol, first["ts"]))
        reason = "accepted"
        if fill is None:
            reason, qty, fill = "not_executable", 0, 0
        elif qty == 0:
            reason = "offset"
        elif first["side"] == "buy" and remaining_bp is not None:
            affordable = remaining_bp // fill
            if affordable < qty:
                qty, reason = affordable, "over_balance"
            remaining_bp -= qty * fill
        elif first["side"] == "sell" and holdings is not None:
            held = holdings.get(symbol, 0)
            if held < qty:
                qty, reason = held, "over_holding"
        diff = (ref - fill) if first["side"] == "buy" else (fill - ref)
        amount = max(0, diff) * qty if fill else 0
        total += amount
        dec.items.append(LineItem(first["attempt_id"], symbol, first["side"], qty, fill, ref,
                                  amount, reason))
    dec.capped = total > rules.cap_per_incident
    dec.amount = min(total, rules.cap_per_incident)
    return dec
