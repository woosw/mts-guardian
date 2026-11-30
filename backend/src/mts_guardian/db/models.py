"""테이블 정의. 엔진(compensation)은 dict를 받으므로 각 모델에 as_dict()를 둔다."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"
    customer_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    account_no: Mapped[str] = mapped_column(String(32))  # 가짜 999-
    os: Mapped[str] = mapped_column(String(16))
    telecom: Mapped[str] = mapped_column(String(16))
    app_version: Mapped[str] = mapped_column(String(16))
    buying_power: Mapped[int | None] = mapped_column(Integer, nullable=True)
    holdings: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Incident(Base):
    __tablename__ = "incidents"
    incident_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    start: Mapped[str] = mapped_column(String(40))  # ISO8601 KST (엔진·데이터 공장과 같은 형식)
    end: Mapped[str | None] = mapped_column(String(40), nullable=True)  # 진행 중이면 None
    feature: Mapped[str] = mapped_column(String(16))
    scope_os: Mapped[str] = mapped_column(String(16), default="all")
    scope_telecom: Mapped[str] = mapped_column(String(16), default="all")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open / closed
    note: Mapped[str] = mapped_column(String(200), default="")

    def as_dict(self) -> dict:
        return {"incident_id": self.incident_id, "start": self.start, "end": self.end}


class OrderAttempt(Base):
    __tablename__ = "order_attempts"
    attempt_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), index=True)
    ts: Mapped[str] = mapped_column(String(40))
    symbol: Mapped[str] = mapped_column(String(12))
    side: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(8))
    price: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8))
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    incident_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    def as_dict(self) -> dict:
        return {c: getattr(self, c) for c in (
            "attempt_id", "customer_id", "ts", "symbol", "side", "order_type", "price", "qty",
            "status", "error_code", "incident_id")}


class Price(Base):
    __tablename__ = "prices"
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), primary_key=True)
    close: Mapped[int] = mapped_column(Integer)


class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    channel: Mapped[str] = mapped_column(String(16), default="app")  # app / capture / text
    claimed: Mapped[dict] = mapped_column(JSON)
    category: Mapped[str | None] = mapped_column(String(24), nullable=True)  # 대조 결과
    attempt_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    incident_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    diffs: Mapped[list] = mapped_column(JSON, default=list)
    # 검토 우선순위 점수 (claim-anomaly). 보상 금액과 무관. 모델 서버 장애면 NULL
    review_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_score_model: Mapped[str | None] = mapped_column(String(48), nullable=True)
    review_scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Decision(Base):
    """보상 판정. 단위 = (손님, 장애). 규칙 버전이 바뀌면 새 행(과거 판정 보존)."""
    __tablename__ = "decisions"
    __table_args__ = (UniqueConstraint("customer_id", "incident_id", "rule_version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), index=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    rule_version: Mapped[str] = mapped_column(String(8))
    amount: Mapped[int] = mapped_column(Integer)
    capped: Mapped[bool] = mapped_column(default=False)
    items: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="offered")  # offered/accepted/disputed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class AuditLog(Base):
    """감사 기록 (ADR 0011): 보상 판정, 이의 제기, 장애 선언·종료."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    actor: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
