"""메시지 처리 함수 (Kafka와 무관한 순수 로직 → 단위 테스트 가능).

- handle_attempt  : order-attempts 메시지 1건 → DB 적재 (attempt_id 기준 멱등)
- handle_incident : incident-events 중 incident_closed → 영향 손님 전원에게 보상 제안
  같은 이벤트가 두 번 와도 판정은 (손님, 장애, 규칙 버전)당 하나라 중복 제안이 없다.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import services as svc
from ..events import EventBus


def handle_attempt(s: Session, value: dict) -> bool:
    new = svc.upsert_attempt(s, value)
    s.commit()
    return new


def handle_incident(s: Session, bus: EventBus, value: dict) -> int:
    if value.get("type") != "incident_closed":
        return 0  # 선언·제안 이벤트는 이 워커가 처리하지 않는다
    try:
        return len(svc.offer_for_incident(s, bus, value["incident_id"]))
    except svc.Conflict:  # 다시 열린 장애 등
        return 0
