"""업무 로직: API와 워커가 같이 쓴다. 판정 자체는 compensation 패키지(순수 함수)가 한다."""
from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from .compensation.reconcile import reconcile
from .compensation.rules import CURRENT, PriceBook, decide
from .db.models import AuditLog, Claim, Customer, Decision, Incident, OrderAttempt, Price
from .events import TOPIC_ATTEMPTS, TOPIC_INCIDENTS, EventBus


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def audit(s: Session, actor: str, action: str, target: str, **detail) -> None:
    s.add(AuditLog(actor=actor, action=action, target=target, detail=detail))


def _get(s: Session, model, key):
    obj = s.get(model, key)
    if obj is None:
        raise NotFound(f"{model.__tablename__}/{key}")
    return obj


# ---- 주문 시도 (워커가 적재) ----
def upsert_attempt(s: Session, row: dict) -> bool:
    """같은 attempt_id가 다시 오면 무시 (Kafka 재전송에도 멱등). 새로 넣었으면 True."""
    if s.get(OrderAttempt, row["attempt_id"]) is not None:
        return False
    cols = {c.key for c in OrderAttempt.__table__.columns}
    s.add(OrderAttempt(**{k: v for k, v in row.items() if k in cols}))
    return True


# ---- 모의 주문 (손님 MTS 화면) ----
# 실제 체결은 없다. 진행 중인 장애가 손님에게 해당하면 데이터 공장과 같은 에러로 실패시킨다.
def quote(s: Session, symbol: str, at: str | None = None) -> Price:
    q = select(Price).where(Price.symbol == symbol)
    if at:
        q = q.where(Price.ts <= at)
    p = s.scalar(q.order_by(Price.ts.desc()).limit(1))
    if p is None:
        raise NotFound(f"quote/{symbol}")
    return p


def quote_series(s: Session, symbol: str, at: str | None = None, limit: int = 120) -> list[Price]:
    q = select(Price).where(Price.symbol == symbol)
    if at:
        q = q.where(Price.ts <= at)
    return list(reversed(s.scalars(q.order_by(Price.ts.desc()).limit(limit)).all()))


def active_incident_for(s: Session, cust: Customer, at: str, feature: str = "order") -> Incident | None:
    from .data_factory.ground_truth import AFFECTS

    for inc in s.scalars(select(Incident).where(Incident.start <= at)):
        if inc.end is not None and at >= inc.end:
            continue
        if (feature in AFFECTS.get(inc.feature, [inc.feature])
                and inc.scope_os in ("all", cust.os) and inc.scope_telecom in ("all", cust.telecom)):
            return inc
    return None


def place_order(s: Session, bus: EventBus, customer_id: str, data: dict, at: str) -> OrderAttempt:
    from .data_factory.ground_truth import FEATURES

    cust = _get(s, Customer, customer_id)
    px = quote(s, data["symbol"], at).close
    price = px if data["order_type"] == "market" or not data.get("price") else data["price"]
    inc = active_incident_for(s, cust, at)
    status, code, inc_id = "filled", None, None
    if inc is not None:
        status, code, inc_id = "failed", FEATURES[inc.feature][0], inc.incident_id
    elif data["side"] == "buy" and cust.buying_power is not None and price * data["qty"] > cust.buying_power:
        status, code = "failed", "E-BAL-INSUFFICIENT"
    a = OrderAttempt(attempt_id=f"O-{uuid.uuid4().hex[:12]}", customer_id=customer_id, ts=at,
                     symbol=data["symbol"], side=data["side"], order_type=data["order_type"],
                     price=price, qty=data["qty"], status=status, error_code=code, incident_id=inc_id)
    s.add(a)
    audit(s, customer_id, "order_placed", a.attempt_id, status=status, incident_id=inc_id)
    s.commit()
    bus.publish(TOPIC_ATTEMPTS, a.attempt_id, a.as_dict())  # 워커 적재는 멱등이라 중복 무해
    return a


def error_text(code: str | None) -> str | None:
    from .data_factory.ground_truth import CUSTOMER_ERRORS, FEATURES

    texts = {c: t for c, t in FEATURES.values()} | dict(CUSTOMER_ERRORS)
    return texts.get(code) if code else None


# ---- 장애 ----
def declare_incident(s: Session, bus: EventBus, actor: str, data: dict) -> Incident:
    if s.get(Incident, data["incident_id"]) is not None:
        raise Conflict("incident exists")
    inc = Incident(**data, status="open")
    s.add(inc)
    audit(s, actor, "incident_declared", inc.incident_id, start=inc.start)
    s.commit()
    bus.publish(TOPIC_INCIDENTS, inc.incident_id, {"type": "incident_declared", **inc.as_dict()})
    return inc


def close_incident(s: Session, bus: EventBus, actor: str, incident_id: str, end: str) -> Incident:
    """장애 종료(구간 확정). 보상 계산은 이벤트를 받은 워커가 한다 (API는 빨리 응답)."""
    inc = _get(s, Incident, incident_id)
    if inc.status == "closed":
        raise Conflict("already closed")
    inc.end, inc.status = end, "closed"
    audit(s, actor, "incident_closed", incident_id, end=end)
    s.commit()
    bus.publish(TOPIC_INCIDENTS, incident_id, {"type": "incident_closed", **inc.as_dict()})
    return inc


# ---- 보상 판정 ----
def _pricebook(s: Session, symbols: set[str]) -> PriceBook:
    rows = s.scalars(select(Price).where(Price.symbol.in_(symbols)).order_by(Price.symbol, Price.ts))
    series: dict[str, list[int]] = {}
    for p in rows:
        series.setdefault(p.symbol, []).append(p.close)
    return PriceBook(series)


def decide_for(s: Session, customer_id: str, incident: Incident, version: str = CURRENT) -> Decision:
    """(손님, 장애) 판정을 만들거나, 같은 규칙 버전이면 기존 것을 돌려준다 (멱등)."""
    existing = s.scalar(select(Decision).where(
        Decision.customer_id == customer_id, Decision.incident_id == incident.incident_id,
        Decision.rule_version == version))
    if existing is not None:
        return existing
    attempts = [a.as_dict() for a in s.scalars(select(OrderAttempt).where(
        OrderAttempt.customer_id == customer_id, OrderAttempt.incident_id == incident.incident_id))]
    cust = _get(s, Customer, customer_id)
    pb = _pricebook(s, {a["symbol"] for a in attempts})
    d = decide(customer_id, incident.as_dict(), attempts, pb, cust.buying_power, cust.holdings,
               version)
    row = Decision(customer_id=customer_id, incident_id=incident.incident_id,
                   rule_version=d.rule_version, amount=d.amount, capped=d.capped,
                   items=[asdict(i) for i in d.items], notes=d.notes)
    s.add(row)
    audit(s, "rules-engine", "decision_made", f"{customer_id}/{incident.incident_id}",
          rule_version=d.rule_version, amount=d.amount)
    return row


def offer_for_incident(s: Session, bus: EventBus, incident_id: str) -> list[Decision]:
    """장애 종료 후: 장애 실패 기록이 있는 손님 모두에게 먼저 보상을 제안 (설계 ⑥)."""
    inc = _get(s, Incident, incident_id)
    if inc.status != "closed":
        raise Conflict("incident not closed")
    custs = sorted(set(s.scalars(select(OrderAttempt.customer_id).where(
        OrderAttempt.incident_id == incident_id, OrderAttempt.status == "failed"))))
    out = [decide_for(s, c, inc) for c in custs]
    s.commit()
    for d in out:
        bus.publish(TOPIC_INCIDENTS, incident_id, {
            "type": "decision_offered", "decision_id": d.id, "customer_id": d.customer_id,
            "amount": d.amount, "rule_version": d.rule_version})
    return out


# ---- 청구 (기록 없는 손님 / 앱 제안과 다르다고 느낀 손님) ----
def submit_claim(s: Session, customer_id: str, claimed: dict, channel: str = "app") -> Claim:
    _get(s, Customer, customer_id)
    attempts = [a.as_dict() for a in s.scalars(select(OrderAttempt).where(
        OrderAttempt.customer_id == customer_id))]
    incidents = [i.as_dict() for i in s.scalars(select(Incident).where(Incident.end.is_not(None)))]
    cl = Claim(claim_id=f"CL-{uuid.uuid4().hex[:12]}", customer_id=customer_id, channel=channel,
               claimed=claimed)
    r = reconcile({"claim_id": cl.claim_id, "customer_id": customer_id, "claimed": claimed},
                  attempts, incidents)
    cl.category, cl.attempt_id, cl.incident_id, cl.diffs = (
        r.category, r.attempt_id, r.incident_id, r.diffs)
    _attach_review_score(s, cl, attempts, incidents)  # 검토 순서용. 보상 판정에는 넘기지 않는다
    s.add(cl)
    audit(s, customer_id, "claim_submitted", cl.claim_id, category=r.category)
    if r.category == "incident_failure":
        decide_for(s, customer_id, _get(s, Incident, r.incident_id))
    s.commit()
    return cl


def _attach_review_score(s: Session, cl: Claim, attempts: list[dict], incidents: list[dict]) -> None:
    """claim-anomaly 점수를 붙인다. 모델 서버가 없거나 실패하면 NULL 로 두고 넘어간다."""
    from datetime import datetime, timezone

    from .review import client as review
    from .review.features import claim_features

    now = datetime.now(timezone.utc)
    others = [{"claim_id": o.claim_id, "customer_id": o.customer_id, "claimed": o.claimed,
               "submitted_at": o.submitted_at.isoformat() if o.submitted_at else None}
              for o in s.scalars(select(Claim).where(Claim.customer_id == cl.customer_id))]
    try:
        f = claim_features({"claim_id": cl.claim_id, "customer_id": cl.customer_id,
                            "claimed": cl.claimed, "submitted_at": now.isoformat()},
                           attempts, incidents, others)
    except Exception:  # 입력값을 못 만들면(형식이 다른 주장 등) 점수 없이
        return
    rs = review.score(f)
    if rs is not None:
        cl.review_score, cl.review_score_model, cl.review_scored_at = rs.score, rs.model, now


def review_queue(s: Session, limit: int = 100) -> list[Claim]:
    """운영 검토 큐: 점수 없는 건 먼저(사람이 봐야 함), 그다음 점수 높은 순."""
    return list(s.scalars(select(Claim).order_by(
        Claim.review_score.desc().nulls_first(), Claim.submitted_at).limit(min(limit, 1000))))


def decision_of_claim(s: Session, cl: Claim) -> Decision | None:
    if cl.incident_id is None:
        return None
    return s.scalar(select(Decision).where(
        Decision.customer_id == cl.customer_id, Decision.incident_id == cl.incident_id)
        .order_by(Decision.id.desc()))


def respond(s: Session, customer_id: str, decision_id: int, action: str, reason: str = "") -> Decision:
    """손님의 원탭 수락 / 이의 제기."""
    d = _get(s, Decision, decision_id)
    if d.customer_id != customer_id:
        raise NotFound("decision")  # 남의 판정은 존재 여부도 알려 주지 않는다
    if d.status != "offered":
        raise Conflict(f"already {d.status}")
    d.status = {"accept": "accepted", "dispute": "disputed"}[action]
    audit(s, customer_id, f"decision_{d.status}", str(d.id), reason=reason)
    s.commit()
    return d
