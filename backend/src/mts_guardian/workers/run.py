"""Kafka 소비자 워커.

실행: python -m mts_guardian.workers.run attempts|incidents
환경변수: KAFKA_BOOTSTRAP, DATABASE_URL

- 소비자 그룹: `guardian-<이름>`. 파드를 늘리면 파티션이 나눠진다 (order-attempts 3개 → 최대 3대).
- 오프셋은 **처리·커밋(DB) 성공 후에만** 수동 커밋 → 최소 한 번 처리. 중복은 핸들러가 멱등이라 무해.
- 처리 실패 메시지는 `<토픽>.dlq`로 보내고 넘어간다 (한 건 때문에 파티션이 멈추지 않게).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import sys

from ..db.session import Database
from ..events import TOPIC_ATTEMPTS, TOPIC_INCIDENTS, KafkaBus
from .handlers import handle_attempt, handle_incident

log = logging.getLogger("worker")


def main(name: str) -> None:
    from confluent_kafka import Consumer

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    topic = {"attempts": TOPIC_ATTEMPTS, "incidents": TOPIC_INCIDENTS}[name]
    db, bus = Database(), KafkaBus()
    c = Consumer({
        "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
        "group.id": f"guardian-{name}",
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    })
    c.subscribe([topic])
    running = True

    def stop(*_):  # noqa: ANN002
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("consuming %s as guardian-%s", topic, name)
    while running:
        msg = c.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            log.warning("kafka error: %s", msg.error())
            continue
        try:
            value = json.loads(msg.value())
            with db.Session() as s:
                n = handle_attempt(s, value) if name == "attempts" else handle_incident(s, bus, value)
            if name == "incidents" and n:
                log.info("offered %d decisions for %s", n, value.get("incident_id"))
        except Exception as e:  # noqa: BLE001
            log.exception("failed offset %s", msg.offset())
            bus.publish(f"{topic}.dlq", (msg.key() or b"").decode(),
                        {"error": repr(e), "raw": msg.value().decode(errors="replace")})
        c.commit(message=msg, asynchronous=False)
    bus.flush()
    c.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "attempts")
