"""FastAPI 앱.

인증은 아직 자리표시자: 손님 API는 `X-Customer-Id`, 운영 API는 `X-Role: ops` 헤더로 구분한다.
(실제 인증·인가는 보안 단계에서 OIDC로 교체. ADR 0011)
실행: uvicorn --factory mts_guardian.api.main:create_app --port 8000
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import services as svc
from ..db.models import AuditLog, Decision, Incident
from ..db.session import Database
from ..events import EventBus, bus_from_env


# ---- 요청·응답 스키마 ----
class ClaimIn(BaseModel):
    symbol: str = Field(examples=["005930"])
    side: Literal["buy", "sell"]
    order_type: Literal["limit", "market"] = "market"
    price: int | None = Field(default=None, ge=0)
    qty: int = Field(gt=0, le=1_000_000)
    time: str = Field(description="ISO8601, 예: 2026-11-27T09:03:00+09:00")
    error_text: str | None = Field(default=None, max_length=500)
    channel: Literal["app", "capture", "text"] = "app"


class TextClaimIn(BaseModel):
    text: str = Field(min_length=5, max_length=2000)
    date: str = Field(description="주문하려던 날짜 YYYY-MM-DD", pattern=r"^\d{4}-\d{2}-\d{2}$")


class IncidentIn(BaseModel):
    incident_id: str = Field(pattern=r"^INC-[0-9A-Za-z-]{1,24}$")
    start: str
    feature: Literal["login", "order", "quote"]
    scope_os: str = "all"
    scope_telecom: str = "all"
    note: str = Field(default="", max_length=200)


class CloseIn(BaseModel):
    end: str


class RespondIn(BaseModel):
    action: Literal["accept", "dispute"]
    reason: str = Field(default="", max_length=1000)


class DecisionOut(BaseModel):
    id: int
    customer_id: str
    incident_id: str
    rule_version: str
    amount: int
    capped: bool
    status: str
    items: list[dict]
    notes: list[str]

    model_config = {"from_attributes": True}


class ClaimOut(BaseModel):
    claim_id: str
    category: str | None
    incident_id: str | None
    diffs: list[str]
    decision: DecisionOut | None


class IncidentOut(BaseModel):
    incident_id: str
    start: str
    end: str | None
    feature: str
    scope_os: str
    scope_telecom: str
    status: str
    note: str

    model_config = {"from_attributes": True}


# ---- 앱 ----
def create_app(db: Database | None = None, bus: EventBus | None = None) -> FastAPI:
    app = FastAPI(title="MTS Guardian API", version="0.1.0")
    app.state.db = db or Database()
    app.state.bus = bus or bus_from_env()

    def get_session(request: Request) -> Iterator[Session]:
        yield from request.app.state.db.session()

    def get_bus(request: Request) -> EventBus:
        return request.app.state.bus

    def customer(x_customer_id: str = Header()) -> str:
        return x_customer_id

    def ops(x_role: str = Header(default="")) -> str:
        if x_role != "ops":
            raise HTTPException(403, "ops only")
        return "ops"

    @app.exception_handler(svc.NotFound)
    async def _nf(_, e):  # noqa: ANN001
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "not found"}, status_code=404)

    @app.exception_handler(svc.Conflict)
    async def _cf(_, e):  # noqa: ANN001
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": str(e)}, status_code=409)

    @app.get("/healthz")
    def healthz(s: Session = Depends(get_session)) -> dict:
        s.execute(text("select 1"))
        return {"ok": True}

    # 손님
    @app.get("/me/decisions", response_model=list[DecisionOut])
    def my_decisions(cid: str = Depends(customer), s: Session = Depends(get_session)):
        return s.scalars(select(Decision).where(Decision.customer_id == cid)
                         .order_by(Decision.id)).all()

    @app.post("/me/decisions/{decision_id}", response_model=DecisionOut)
    def respond(decision_id: int, body: RespondIn, cid: str = Depends(customer),
                s: Session = Depends(get_session)):
        return svc.respond(s, cid, decision_id, body.action, body.reason)

    @app.post("/me/claims", response_model=ClaimOut, status_code=201)
    def submit(body: ClaimIn, cid: str = Depends(customer), s: Session = Depends(get_session)):
        claimed = body.model_dump(exclude={"channel"})
        cl = svc.submit_claim(s, cid, claimed, body.channel)
        d = svc.decision_of_claim(s, cl)
        return ClaimOut(claim_id=cl.claim_id, category=cl.category, incident_id=cl.incident_id,
                        diffs=cl.diffs, decision=DecisionOut.model_validate(d) if d else None)

    @app.post("/me/claims/text", status_code=201)
    def submit_text(body: TextClaimIn, cid: str = Depends(customer), s: Session = Depends(get_session)):
        """앱 기록이 없는 손님: 말로 설명 → 추출(LLM 또는 규칙) → 필수 항목이 있으면 청구·대조.
        추출 결과는 손님에게 다시 보여 주고 확인받는 용도이며, 보상 수량·가격은 언제나 기록 기준이다."""
        from ..llm.extraction.client import extract

        ex = extract(body.text)
        f = ex.fields
        out = {"extraction": {"fields": f, "source": ex.source, "prompt_version": ex.prompt_version,
                              "needs_review": ex.needs_review, "problems": ex.problems,
                              "injection_score": ex.injection_score}}
        missing = [k for k in ("symbol", "side", "qty", "time_from") if f[k] is None]
        if missing:
            return out | {"status": "need_more_info", "missing": missing}
        h1, m1 = map(int, f["time_from"].split(":"))
        h2, m2 = map(int, (f["time_to"] or f["time_from"]).split(":"))
        mid = (h1 * 60 + m1 + h2 * 60 + m2) // 2
        claimed = {"symbol": f["symbol"], "side": f["side"], "order_type": "market",
                   "price": f["price"], "qty": f["qty"],
                   "time": f"{body.date}T{mid // 60:02d}:{mid % 60:02d}:00+09:00", "error_text": None}
        cl = svc.submit_claim(s, cid, claimed, "text")
        d = svc.decision_of_claim(s, cl)
        return out | {"status": "submitted", "claim": ClaimOut(
            claim_id=cl.claim_id, category=cl.category, incident_id=cl.incident_id, diffs=cl.diffs,
            decision=DecisionOut.model_validate(d) if d else None).model_dump()}

    # 운영
    @app.get("/incidents", response_model=list[IncidentOut])
    def incidents(s: Session = Depends(get_session)):
        return s.scalars(select(Incident).order_by(Incident.start)).all()

    @app.post("/ops/incidents", response_model=IncidentOut, status_code=201)
    def declare(body: IncidentIn, actor: str = Depends(ops), s: Session = Depends(get_session),
                bus: EventBus = Depends(get_bus)):
        return svc.declare_incident(s, bus, actor, body.model_dump())

    @app.post("/ops/incidents/{incident_id}/close", response_model=IncidentOut)
    def close(incident_id: str, body: CloseIn, actor: str = Depends(ops),
              s: Session = Depends(get_session), bus: EventBus = Depends(get_bus)):
        return svc.close_incident(s, bus, actor, incident_id, body.end)

    @app.get("/ops/decisions", response_model=list[DecisionOut])
    def decisions(incident_id: str | None = None, status: str | None = None,
                  _: str = Depends(ops), s: Session = Depends(get_session)):
        q = select(Decision).order_by(Decision.id)
        if incident_id:
            q = q.where(Decision.incident_id == incident_id)
        if status:
            q = q.where(Decision.status == status)
        return s.scalars(q.limit(500)).all()

    @app.get("/ops/claims/review")
    def review_queue(limit: int = 100, _: str = Depends(ops), s: Session = Depends(get_session)):
        """검토 큐: 점수 없는 건 먼저, 그다음 claim-anomaly 점수 높은 순. 손님 응답에는 점수를 싣지 않는다."""
        return [{"claim_id": c.claim_id, "customer_id": c.customer_id, "channel": c.channel,
                 "category": c.category, "diffs": c.diffs, "claimed": c.claimed,
                 "submitted_at": c.submitted_at.isoformat() if c.submitted_at else None,
                 "review_score": c.review_score, "review_score_model": c.review_score_model}
                for c in svc.review_queue(s, limit)]

    @app.get("/ops/audit")
    def audit_log(limit: int = 100, _: str = Depends(ops), s: Session = Depends(get_session)):
        rows = s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000)))
        return [{"at": r.at.isoformat(), "actor": r.actor, "action": r.action, "target": r.target,
                 "detail": r.detail} for r in rows]

    return app
