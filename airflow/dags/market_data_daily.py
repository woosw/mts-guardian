"""평일 16:00(KST) 시장/주문 텔레메트리 일일 요약 DAG.

장 마감 후 하루치 주문 시도·앱 텔레메트리 샘플을 합성해 요약(JSON)을 만든다.
표준 라이브러리만 사용한다. 요약은 태스크 로그에 출력하고 XCom 으로 넘긴다.
"""
from __future__ import annotations

import json
import random
from datetime import datetime

import pendulum
from airflow.sdk import dag, task

KST = pendulum.timezone("Asia/Seoul")


@dag(
    dag_id="market_data_daily",
    schedule="0 16 * * 1-5",  # 평일 16:00 Asia/Seoul
    start_date=datetime(2026, 1, 1, tzinfo=KST),
    catchup=False,
    tags=["mts-guardian", "batch"],
)
def market_data_daily():
    @task
    def generate_sample() -> dict:
        """합성 주문 시도 + 텔레메트리 샘플 생성 (재현 가능하도록 고정 시드)."""
        rng = random.Random(42)
        orders = [
            {
                "minute": m,
                "attempts": rng.randint(800, 1600),
                "failures": rng.randint(0, 25),
            }
            for m in range(390)  # 09:00~15:30 = 390분
        ]
        telemetry = [
            {"minute": m, "p95_ms": round(rng.gauss(180, 25), 1)} for m in range(390)
        ]
        # TODO: pykrx 로 실제 공개 시세(종가/거래량) 수집을 여기에 추가
        return {"orders": orders, "telemetry": telemetry}

    @task
    def summarize(sample: dict) -> dict:
        """샘플을 하루 요약으로 줄이고 로그 + XCom(반환값)으로 남긴다."""
        orders, tel = sample["orders"], sample["telemetry"]
        attempts = sum(o["attempts"] for o in orders)
        failures = sum(o["failures"] for o in orders)
        worst = max(tel, key=lambda t: t["p95_ms"])
        summary = {
            "minutes": len(orders),
            "total_attempts": attempts,
            "total_failures": failures,
            "failure_rate": round(failures / attempts, 5),
            "worst_p95_ms": worst["p95_ms"],
            "worst_p95_minute": worst["minute"],
        }
        print("SUMMARY " + json.dumps(summary, ensure_ascii=False))
        return summary

    summarize(generate_sample())


market_data_daily()
