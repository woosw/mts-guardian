from datetime import date

from mts_guardian.compensation.reconcile import reconcile
from mts_guardian.compensation.rules import PriceBook, decide
from mts_guardian.data_factory.ground_truth import generate
from dataclasses import asdict

INC = {"incident_id": "INC-1", "start": "2026-11-27T09:00:00+09:00", "end": "2026-11-27T09:10:00+09:00"}
# 09:00~09:10 가격 1000 → 장애 끝(09:10) 1200
PB = PriceBook({"X": [1000] * 10 + [1200] * 20, "Y": [1000] * 10 + [800] * 20})


def att(aid, ts_min, symbol="X", side="buy", qty=10, order_type="market", price=1000,
        status="failed", inc="INC-1", cust="C1"):
    return {"attempt_id": aid, "customer_id": cust, "ts": f"2026-11-27T09:{ts_min:02d}:30+09:00",
            "symbol": symbol, "side": side, "order_type": order_type, "price": price, "qty": qty,
            "status": status, "error_code": "E-ORDER-504" if inc else None, "incident_id": inc}


def test_first_attempt_only_and_amount():
    d = decide("C1", INC, [att("a1", 1), att("a2", 2, qty=100)], PB)
    assert d.amount == (1200 - 1000) * 10
    assert [i.reason for i in d.items] == ["not_first", "accepted"]
    assert d.rule_version == "v1"


def test_opposite_side_offsets_free_option():
    d = decide("C1", INC, [att("a1", 1, qty=10), att("a2", 2, side="sell", qty=10)], PB)
    assert d.amount == 0


def test_gain_not_clawed_back_and_sell_side():
    assert decide("C1", INC, [att("a1", 1, symbol="Y")], PB).amount == 0  # 매수했으면 손해
    assert decide("C1", INC, [att("a1", 1, symbol="Y", side="sell")], PB).amount == 200 * 10


def test_unexecutable_limit_price():
    d = decide("C1", INC, [att("a1", 1, order_type="limit", price=900)], PB)
    assert d.amount == 0 and d.items[0].reason == "not_executable"


def test_balance_holdings_and_cap():
    d = decide("C1", INC, [att("a1", 1, qty=10)], PB, buying_power=5000)
    assert d.amount == 200 * 5 and d.items[0].reason == "over_balance"
    d = decide("C1", INC, [att("a1", 1, symbol="Y", side="sell")], PB, holdings={"Y": 3})
    assert d.amount == 200 * 3
    d = decide("C1", INC, [att("a1", 1, qty=100_000)], PB)
    assert d.capped and d.amount == 1_000_000


def test_reconcile_categories():
    attempts = [att("a1", 1), att("a2", 30, status="filled", inc=None, cust="C2")]
    def claim(cid, cust, m, sym="X"):
        return {"claim_id": cid, "customer_id": cust, "claimed": {
            "symbol": sym, "side": "buy", "price": 1000, "qty": 10,
            "time": f"2026-11-27T09:{m:02d}:00+09:00"}}
    assert reconcile(claim("c1", "C1", 1), attempts, [INC]).category == "incident_failure"
    assert reconcile(claim("c2", "C2", 30), attempts, [INC]).category == "filled"
    assert reconcile(claim("c3", "C9", 1), attempts, [INC]).category == "no_record"
    r = reconcile(claim("c4", "C1", 5, sym="Y"), attempts, [INC])  # 착오: 종목 틀림
    assert r.category == "incident_failure" and "symbol" in r.diffs


def test_false_claims_never_paid_on_generated_day():
    g = generate(date(2026, 11, 27), seed=42, n_customers=500)
    attempts = [asdict(a) for a in g["order_attempts"]]
    incidents = {i.incident_id: asdict(i) for i in g["incidents"]}
    pb = PriceBook(g["prices"])
    for c in g["claims"]:
        r = reconcile(asdict(c), attempts, list(incidents.values()))
        if c.truth_label == "false":
            assert r.category != "incident_failure"
        else:
            assert r.category == "incident_failure"
            d = decide(c.customer_id, incidents[r.incident_id], attempts, pb)
            assert d.amount >= 0
