"""장애 감지 입력값과 평가 (KFP 컴포넌트와 테스트가 같은 코드를 쓴다).

v2 변경점 (오경보 50건/일 → 줄이기):
- 시간대 기준선: 여러 학습일의 같은 시각(분) × 기능 × 통신사 중앙값과 비교한다.
  장 시작 급증처럼 '원래 많은' 트래픽을 정상으로 본다.
- 입력값: req_ratio(평소 대비 요청량, log), err_excess(평소보다 높은 오류율),
  p95_ratio(평소 대비 응답시간, log), failures(실패 건수: 요청 2~3건짜리 칸의 오류율 튐 완화)
- 연속 k분 이상 이상일 때만 경보 (디바운스)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

KEYS = ["tod", "feature", "telecom"]
FEATURES = ["req_ratio", "err_excess", "p95_ratio", "failures"]


def coarsen(df_1m: pd.DataFrame) -> pd.DataFrame:
    """telemetry_1m(분×기능×통신사×OS×버전) → 분×기능×통신사."""
    g = df_1m.groupby(["minute", "feature", "telecom"])
    out = g.agg(requests=("requests", "sum"), failures=("failures", "sum"),
                p95_ms=("p95_ms", "max"),
                label=("label_incident_id", lambda s: next((x for x in s if x), ""))).reset_index()
    out["error_rate"] = (out.failures / out.requests.where(out.requests > 0)).fillna(0.0)
    t = pd.to_datetime(out.minute)
    out["tod"] = t.dt.hour * 60 + t.dt.minute
    return out


def build_baseline(days: list[pd.DataFrame], window: int = 5) -> pd.DataFrame:
    """학습일들의 같은 시각 중앙값을 앞뒤 window분으로 부드럽게 한 기준선.
    학습일에도 장애가 있으므로 라벨 칸은 빼고 계산한다 (중앙값이라 일부 섞여도 견고)."""
    allx = pd.concat([d[d.label == ""] for d in days])
    med = allx.groupby(KEYS)[["requests", "error_rate", "p95_ms"]].median().reset_index()
    med = med.sort_values(KEYS)
    for c in ["requests", "error_rate", "p95_ms"]:
        med[c] = med.groupby(["feature", "telecom"])[c].transform(
            lambda s: s.rolling(2 * window + 1, center=True, min_periods=1).median())
    return med.rename(columns={"requests": "req_med", "error_rate": "err_med", "p95_ms": "p95_med"})


def add_features(df: pd.DataFrame, base: pd.DataFrame) -> pd.DataFrame:
    x = df.merge(base, on=KEYS, how="left")
    x[["req_med", "err_med", "p95_med"]] = x[["req_med", "err_med", "p95_med"]].fillna(
        {"req_med": 0.0, "err_med": 0.0, "p95_med": 0.0})
    x["req_ratio"] = np.log1p(x.requests) - np.log1p(x.req_med)
    x["err_excess"] = x.error_rate - x.err_med
    x["p95_ratio"] = np.log1p(x.p95_ms) - np.log1p(x.p95_med)
    return x


def binomial_z(x: pd.DataFrame, p_floor: float = 0.01) -> np.ndarray:
    """설계 3-2 '1차: 시간대 보정 통계 모델'.
    평소 같은 시각 오류율 p0 로 요청 n 건 중 실패 f 건이 나올 확률이 얼마나 낮은가 (z-점수).
    요청이 적은 칸은 분모가 작아 z 가 크게 안 나오므로 2~3건짜리 칸의 튐에 강하다."""
    p0 = np.maximum(x.err_med.to_numpy(), p_floor)
    n = x.requests.to_numpy()
    return (x.failures.to_numpy() - n * p0) / np.sqrt(n * p0 * (1 - p0) + 1e-9)


def latency_flag(x: pd.DataFrame, thr: float, min_req: int = 5) -> np.ndarray:
    """응답시간 감지: 평소 같은 시각 p95 대비 log 비율이 thr 를 넘는 칸.
    서서히 느려지는 장애는 실패보다 지연이 먼저 커지므로 오류 z-점수와 함께 쓴다.
    요청이 적은 칸은 p95 가 한두 건에 휘둘리므로 min_req 건 이상만 본다."""
    return ((x.p95_ratio.to_numpy() > thr) & (x.requests.to_numpy() >= min_req)).astype(int)


def detect(x: pd.DataFrame, det: dict) -> np.ndarray:
    """감지기 설정 하나로 칸별 원시 이상 여부 (디바운스 전). KFP·서빙·분석이 같이 쓴다."""
    if det["type"] == "iforest":
        return (det["model"].predict(x[FEATURES]) == -1).astype(int)
    raw = (binomial_z(x) > det["threshold"]).astype(int)
    if det.get("latency") is not None:
        raw = raw | latency_flag(x, det["latency"], det.get("min_req", 5))
    return raw


def debounce(df: pd.DataFrame, raw: np.ndarray, k: int) -> np.ndarray:
    """기능×통신사별로 k분 연속 이상일 때부터 경보 (k=1 이면 그대로)."""
    s = pd.Series(raw.astype(int), index=df.index)
    if k <= 1:
        return s.to_numpy()
    out = pd.Series(0, index=df.index)
    for _, idx in df.sort_values("minute").groupby(["feature", "telecom"]).groups.items():
        run = s.loc[idx].groupby((s.loc[idx] != s.loc[idx].shift()).cumsum()).cumsum()
        out.loc[idx] = ((s.loc[idx] == 1) & (run >= k)).astype(int)
    return out.to_numpy()


def score(df: pd.DataFrame, pred: np.ndarray, incidents: list[dict]) -> dict:
    """설계 3-3 지표: 장애 단위 재현율, MTTD, 하루 오경보 수, 칸 단위 정밀도·재현율."""
    d = df.assign(pred=pred)
    detected, mttds = 0, []
    by_kind: dict[str, list[int]] = {}
    for i in incidents:
        hits = d[(d.label == i["incident_id"]) & (d.pred == 1)]
        by_kind.setdefault(i.get("kind", "outage"), []).append(int(len(hits) > 0))
        if len(hits):
            detected += 1
            first = pd.to_datetime(hits.minute).min()
            mttds.append((first - pd.to_datetime(i["start"][:16])).total_seconds() / 60)
    fa = 0
    for _, g in d.sort_values("minute").groupby(["feature", "telecom"]):
        flag = ((g.pred == 1) & (g.label == "")).astype(int)
        fa += int(((flag == 1) & (flag.shift(fill_value=0) == 0)).sum())
    y = (d.label != "").astype(int)
    tp = int(((y == 1) & (d.pred == 1)).sum())
    return {
        "incident_recall": detected / len(incidents) if incidents else 0.0,
        "mttd_minutes_mean": float(np.mean(mttds)) if mttds else -1.0,
        "false_alarms_per_day": float(fa),
        "row_precision": tp / max(1, int(d.pred.sum())),
        "row_recall": tp / max(1, int(y.sum())),
        # 유형별 재현율 (outage / partial / slowdown). 쉬운 장애에 가려진 약점을 본다.
        **{f"recall_{k}": sum(v) / len(v) for k, v in sorted(by_kind.items())},
    }
