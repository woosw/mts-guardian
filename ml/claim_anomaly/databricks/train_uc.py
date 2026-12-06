# Databricks notebook source
# MAGIC %md
# MAGIC # 청구 이상 탐지 — 학습 · MLflow 기록 · Unity Catalog 등록
# MAGIC
# MAGIC - 입력: UC 볼륨 `/Volumes/<catalog>/<schema>/raw/claim_anomaly/{train,val,test}.parquet`
# MAGIC   (로컬 `ml/claim_anomaly/dataset.py` 생성기와 같은 날짜 분할, 날짜 단위로 세트 분리)
# MAGIC - 후보: 로지스틱 회귀 2개 + HistGradientBoosting 4개 → 검증 PR-AUC 로 선택 (`train.py` 와 같은 규칙)
# MAGIC - 기록: 후보마다 MLflow 중첩 실행, 선택 모델은 시험 세트에서 규칙 점수(rule_score) 기준선과 비교
# MAGIC - 등록: `<catalog>.<schema>.claim_anomaly`, 기준선보다 좋을 때만 별칭 `champion`

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "mts_guardian")
CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
BASE = f"/Volumes/{CATALOG}/{SCHEMA}/raw/claim_anomaly"
MODEL_NAME = f"{CATALOG}.{SCHEMA}.claim_anomaly"

# COMMAND ----------

import json

import mlflow
import numpy as np
import pandas as pd
from mlflow.models import infer_signature
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

meta = json.load(open(f"{BASE}/meta.json"))
FEATURES = meta["features"]
df = {k: pd.read_parquet(f"{BASE}/{k}.parquet") for k in ("train", "val", "test")}

# Delta 테이블로도 남긴다 (카탈로그에서 데이터 계보·미리보기 확인용)
for k, d in df.items():
    spark.createDataFrame(d).write.mode("overwrite").option("overwriteSchema", "true") \
        .saveAsTable(f"{CATALOG}.{SCHEMA}.claim_features_{k}")

display(pd.DataFrame({k: {"rows": len(d), "suspicious": int(d.suspicious.sum())} for k, d in df.items()}).T)

# COMMAND ----------

TOP_K = (20, 50)


def precision_at_k(y, score, k):
    k = min(k, len(y))
    order = np.argsort(-score, kind="stable")[:k]
    return float(np.mean(y[order])) if k else 0.0


def metrics(y, score):
    y, score = np.asarray(y), np.asarray(score, dtype=float)
    out = {"pr_auc": float(average_precision_score(y, score))}
    for k in TOP_K:
        out[f"p_at_{k}"] = precision_at_k(y, score, k)
    out["p_at_10pct"] = precision_at_k(y, score, max(1, len(y) // 10))
    return out


def candidates():
    c = [("logreg_C1", {"model": "logreg", "C": 1.0},
          make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))),
         ("logreg_C0.1", {"model": "logreg", "C": 0.1},
          make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)))]
    for depth in (3, 6):
        for lr in (0.05, 0.1):
            c.append((f"hgb_d{depth}_lr{lr}", {"model": "hgb", "max_depth": depth, "learning_rate": lr},
                      HistGradientBoostingClassifier(max_depth=depth, learning_rate=lr, max_iter=300,
                                                     random_state=0)))
    return c

# COMMAND ----------

mlflow.set_registry_uri("databricks-uc")
user = spark.sql("select current_user()").first()[0]
mlflow.set_experiment(f"/Users/{user}/mts-guardian-claim-anomaly")

tr, va, te = df["train"], df["val"], df["test"]
with mlflow.start_run(run_name="select-and-register") as parent:
    mlflow.log_params({"features": len(FEATURES), "train_rows": len(tr), "val_rows": len(va),
                       "test_rows": len(te), "splits": json.dumps(meta["splits"])})
    best = None
    for name, params, m in candidates():
        with mlflow.start_run(run_name=name, nested=True):
            m.fit(tr[FEATURES], tr["suspicious"])
            r = metrics(va["suspicious"], m.predict_proba(va[FEATURES])[:, 1])
            mlflow.log_params(params)
            mlflow.log_metrics({f"val_{k}": v for k, v in r.items()})
        if best is None or r["pr_auc"] > best[2]["pr_auc"]:
            best = (name, m, r)

    name, model, val_r = best
    test_model = metrics(te["suspicious"], model.predict_proba(te[FEATURES])[:, 1])
    test_rule = metrics(te["suspicious"], te["rule_score"])
    mlflow.log_param("chosen", name)
    mlflow.log_metrics({**{f"val_{k}": v for k, v in val_r.items()},
                        **{f"test_{k}": v for k, v in test_model.items()},
                        **{f"baseline_test_{k}": v for k, v in test_rule.items()}})

    by_reason = te.assign(score=model.predict_proba(te[FEATURES])[:, 1]) \
        .groupby(["truth_label", "false_reason"]).agg(n=("score", "size"), model=("score", "mean"),
                                                      rule=("rule_score", "mean")).round(3).reset_index()
    mlflow.log_table(by_reason, "test_by_reason.json")

    sample = te[FEATURES].head(5)
    info = mlflow.sklearn.log_model(model, artifact_path="model", registered_model_name=MODEL_NAME,
                                    signature=infer_signature(sample, model.predict_proba(sample)[:, 1]),
                                    input_example=sample)

# COMMAND ----------

from mlflow import MlflowClient

client = MlflowClient()
version = max(int(v.version) for v in client.search_model_versions(f"name='{MODEL_NAME}'"))
better = test_model["pr_auc"] > test_rule["pr_auc"]
client.set_model_version_tag(MODEL_NAME, str(version), "beats_baseline", str(better).lower())
if better:
    client.set_registered_model_alias(MODEL_NAME, "champion", str(version))

display(pd.DataFrame([{"set": "test", "who": "model (" + name + ")", **test_model},
                      {"set": "test", "who": "baseline rule_score", **test_rule}]))
print(f"{MODEL_NAME} v{version} champion={better}")
display(by_reason)
