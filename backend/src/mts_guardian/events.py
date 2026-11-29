"""이벤트 발행. 코드는 EventBus만 알고, Kafka인지 메모리인지는 몰라도 된다.

토픽 (deploy/kafka/topics.yaml):
- order-attempts  : 주문 시도 기록 (앱 게이트웨이 → 워커가 DB에 적재). key = customer_id
- incident-events : 장애 선언·종료, 보상 제안 이벤트. key = incident_id
"""
from __future__ import annotations

import json
import os
from typing import Protocol

TOPIC_ATTEMPTS = "order-attempts"
TOPIC_INCIDENTS = "incident-events"


class EventBus(Protocol):
    def publish(self, topic: str, key: str, value: dict) -> None: ...


class MemoryBus:
    """테스트·로컬용. 발행된 이벤트를 쌓아 둔다."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict]] = []

    def publish(self, topic: str, key: str, value: dict) -> None:
        self.sent.append((topic, key, value))


class KafkaBus:
    def __init__(self, bootstrap: str | None = None):
        from confluent_kafka import Producer  # 실행 환경에서만 필요

        self.p = Producer({
            "bootstrap.servers": bootstrap or os.environ["KAFKA_BOOTSTRAP"],
            "enable.idempotence": True,  # 재시도해도 중복 기록 없음
            "acks": "all",
        })

    def publish(self, topic: str, key: str, value: dict) -> None:
        self.p.produce(topic, key=key.encode(), value=json.dumps(value, ensure_ascii=False).encode())
        self.p.poll(0)

    def flush(self) -> None:
        self.p.flush(10)


def bus_from_env() -> EventBus:
    return KafkaBus() if os.environ.get("KAFKA_BOOTSTRAP") else MemoryBus()
