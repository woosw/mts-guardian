"""학습·선택·평가 (KFP 컴포넌트와 로컬 실험이 같이 쓴다).

후보: 로지스틱 회귀(표준화) / HistGradientBoosting 몇 가지. 검증 세트 PR-AUC 로 고르고,
시험 세트에서는 기준선(rule_score)과 같은 지표로 비교한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from claim_anomaly.features import FEATURES

TOP_K = (20, 50)


def precision_at_k(y: np.ndarray, score: np.ndarray, k: int) -> float:
    k = min(k, len(y))
    order = np.argsort(-score, kind="stable")[:k]
    return float(np.mean(y[order])) if k else 0.0


def metrics(y, score) -> dict:
    y, score = np.asarray(y), np.asarray(score, dtype=float)
    out = {"pr_auc": float(average_precision_score(y, score)), "positives": int(y.sum()), "n": len(y)}
    for k in TOP_K:
        out[f"p_at_{k}"] = precision_at_k(y, score, k)
    out["p_at_10pct"] = precision_at_k(y, score, max(1, len(y) // 10))
    return out


def candidates() -> list[tuple[str, object]]:
    c = [("logreg C=1", make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))),
         ("logreg C=0.1", make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)))]
    for depth in (3, 6):
        for lr in (0.05, 0.1):
            c.append((f"hgb depth={depth} lr={lr}", HistGradientBoostingClassifier(
                max_depth=depth, learning_rate=lr, max_iter=300, random_state=0)))
    return c


def fit_select(train: pd.DataFrame, val: pd.DataFrame):
    """반환: (이름, 학습된 모델, 검증 지표, 시도 목록)."""
    best, trials = None, []
    for name, m in candidates():
        m.fit(train[FEATURES], train["suspicious"])
        r = metrics(val["suspicious"], m.predict_proba(val[FEATURES])[:, 1])
        trials.append({"candidate": name, **r})
        if best is None or r["pr_auc"] > best[2]["pr_auc"]:
            best = (name, m, r)
    return (*best, trials)


def score(model, df: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(df[FEATURES])[:, 1]
