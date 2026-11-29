"""Katib 트라이얼: 합성 텔레메트리로 IsolationForest 를 학습하고 held-out 데이터에서 평가한다.

데이터 생성 로직은 ml/pipelines/demo_detection.py 의 generate_telemetry 와 같은 신호(requests/error_rate/p95_ms)를
쓰되, 평가용 데이터에는 강도가 서로 다른 장애 여러 개를 심는다 (KFP 컴포넌트는 함수 안에 import 가 갇혀 있어 복제).
시드를 고정해 같은 파라미터 → 같은 결과 (재현 가능), 파라미터가 바뀌면 지표도 달라진다.

Katib StdOut 수집기가 `name=value` 줄을 읽는다. 지표 줄 외에는 `=` 숫자 패턴을 쓰지 않는다.
"""
import argparse

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score

FEATURES = ["requests", "error_rate", "p95_ms"]


def make_telemetry(minutes: int, outages: list, seed: int) -> pd.DataFrame:
    """1분 단위 신호 + 장애 구간 [(start, len, severity 0~1), ...]. severity 가 낮을수록 약한 장애."""
    rng = np.random.default_rng(seed)
    t = np.arange(minutes)
    base_req = 1000 + 600 * np.exp(-((t % 390) / 20.0))  # 장 시작 급증
    req = rng.poisson(base_req)
    err = rng.normal(0.01, 0.003, minutes).clip(0)
    p95 = rng.normal(250, 30, minutes)
    label = np.zeros(minutes, dtype=int)
    for start, length, sev in outages:
        s, e = start, start + length
        err[s:e] += 0.25 * sev
        p95[s:e] += 1500 * sev
        req[s:e] = (req[s:e] * (1 - 0.6 * sev)).astype(int)
        label[s:e] = 1
    return pd.DataFrame({"requests": req, "error_rate": err, "p95_ms": p95, "label": label})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n_estimators", type=int, default=100)
    ap.add_argument("--contamination", type=float, default=0.01)
    ap.add_argument("--max_samples", type=float, default=1.0, help="각 트리가 보는 표본 비율 (0~1)")
    a = ap.parse_args()

    # 학습: 장애가 조금 섞인 3900분 (비지도 — label 은 학습에 쓰지 않음)
    train = make_telemetry(3900, [(700, 12, 0.8), (2100, 15, 1.0), (3300, 10, 0.6)], seed=1)
    # 평가: 학습에 없던 5일치 1950분, 강도가 다른 장애 5개 (약한 장애일수록 잡기 어려움)
    test = make_telemetry(
        1950, [(150, 15, 1.0), (480, 12, 0.5), (800, 10, 0.3), (1200, 20, 0.8), (1650, 15, 0.4)], seed=2
    )

    model = IsolationForest(
        n_estimators=a.n_estimators, contamination=a.contamination, max_samples=a.max_samples, random_state=0
    ).fit(train[FEATURES])
    pred = (model.predict(test[FEATURES]) == -1).astype(int)

    f1 = f1_score(test.label, pred, zero_division=0)
    recall = recall_score(test.label, pred, zero_division=0)
    precision = precision_score(test.label, pred, zero_division=0)
    print(f"trial params: n_estimators {a.n_estimators}, contamination {a.contamination}, max_samples {a.max_samples}")
    print(f"f1={f1:.4f}")
    print(f"recall={recall:.4f}")
    print(f"precision={precision:.4f}")


if __name__ == "__main__":
    main()
