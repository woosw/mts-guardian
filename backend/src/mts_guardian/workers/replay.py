"""정답 사건의 주문 시도를 order-attempts 토픽으로 흘려 보낸다 (앱 게이트웨이 흉내).

실행: python -m mts_guardian.workers.replay data/generated/20261127_seed42
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ..events import TOPIC_ATTEMPTS, KafkaBus


def main(folder: str) -> None:
    bus = KafkaBus()
    n = 0
    with open(Path(folder) / "order_attempts.jsonl", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            bus.publish(TOPIC_ATTEMPTS, row["customer_id"], row)
            n += 1
    bus.flush()
    print(f"sent {n} attempts")


if __name__ == "__main__":
    main(sys.argv[1])
