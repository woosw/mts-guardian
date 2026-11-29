"""데모 파이프라인: 합성 텔레메트리 → 장애 감지 모델 학습 → 평가.

KFP 설치가 제대로 동작하는지 확인하고, 이후 실제 파이프라인의 뼈대가 된다.
실행: python ml/pipelines/demo_detection.py --host http://127.0.0.1:8090
"""
import argparse
from typing import NamedTuple

from kfp import client, dsl
from kfp.dsl import Dataset, Input, Metrics, Model, Output

IMAGE = "python:3.12-slim"
MLFLOW_PKGS = ["mlflow-skinny==3.18.0"]  # 서버와 같은 버전
PKGS = ["pandas==2.2.3", "numpy==2.1.3", "scikit-learn==1.5.2"]
MLFLOW_URI = "http://mlflow.mlflow.svc.cluster.local:5000"


@dsl.component(base_image=IMAGE, packages_to_install=PKGS)
def generate_telemetry(minutes: int, outage_start: int, outage_len: int, data: Output[Dataset]):
    """1분 단위 앱 신호를 만들고 장애 구간을 심는다 (정답 label 포함)."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(42)
    t = np.arange(minutes)
    base_req = 1000 + 600 * np.exp(-((t % 390) / 20.0))  # 장 시작 급증
    req = rng.poisson(base_req)
    err = rng.normal(0.01, 0.003, minutes).clip(0)
    p95 = rng.normal(250, 30, minutes)
    label = np.zeros(minutes, dtype=int)
    s, e = outage_start, outage_start + outage_len
    err[s:e] += 0.25
    p95[s:e] += 1500
    req[s:e] = (req[s:e] * 0.4).astype(int)
    label[s:e] = 1
    pd.DataFrame({"minute": t, "requests": req, "error_rate": err, "p95_ms": p95, "label": label}).to_csv(
        data.path, index=False
    )


@dsl.component(base_image=IMAGE, packages_to_install=PKGS + MLFLOW_PKGS)
def train_detector(
    data: Input[Dataset], contamination: float, mlflow_uri: str, model: Output[Model]
) -> NamedTuple("TrainOut", [("run_id", str), ("version", str)]):
    """Isolation Forest 학습 → MLflow 에 params/모델 기록, 레지스트리 등록, alias staging 지정."""
    import pickle

    import mlflow
    import pandas as pd
    from mlflow import MlflowClient
    from sklearn.ensemble import IsolationForest

    df = pd.read_csv(data.path)
    X = df[["requests", "error_rate", "p95_ms"]]
    m = IsolationForest(contamination=contamination, random_state=0).fit(X)
    with open(model.path, "wb") as f:
        pickle.dump(m, f)
    model.metadata["algorithm"] = "IsolationForest"

    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("mts-detection")
    with mlflow.start_run() as run:
        mlflow.log_params({"algorithm": "IsolationForest", "contamination": contamination, "rows": len(df)})
        mlflow.sklearn.log_model(
            m, name="model", registered_model_name="incident-detector", serialization_format="cloudpickle"
        )  # 기본 skops 는 추가 패키지 필요
        run_id = run.info.run_id
    c = MlflowClient()
    version = str(max(int(v.version) for v in c.search_model_versions(f"name='incident-detector' and run_id='{run_id}'")))
    c.set_registered_model_alias("incident-detector", "staging", version)
    return run_id, version


@dsl.component(base_image=IMAGE, packages_to_install=PKGS + MLFLOW_PKGS)
def evaluate(
    data: Input[Dataset], model: Input[Model], mlflow_uri: str, run_id: str, metrics: Output[Metrics]
) -> float:
    """장애 구간 재현율, 정밀도, 탐지 지연(분)을 기록한다."""
    import pickle

    import pandas as pd
    from sklearn.metrics import precision_score, recall_score

    df = pd.read_csv(data.path)
    with open(model.path, "rb") as f:
        m = pickle.load(f)
    pred = (m.predict(df[["requests", "error_rate", "p95_ms"]]) == -1).astype(int)
    recall = float(recall_score(df.label, pred))
    precision = float(precision_score(df.label, pred, zero_division=0))
    start = int(df.index[df.label == 1][0])
    hits = df.index[(pred == 1) & (df.index >= start)]
    mttd = float(hits[0] - start) if len(hits) else -1.0
    metrics.log_metric("recall", recall)
    metrics.log_metric("precision", precision)
    metrics.log_metric("mttd_minutes", mttd)

    import mlflow

    mlflow.set_tracking_uri(mlflow_uri)
    with mlflow.start_run(run_id=run_id):  # 학습 때 만든 run 에 이어서 기록
        mlflow.log_metrics({"recall": recall, "precision": precision, "mttd_minutes": mttd})
    return recall


@dsl.component(base_image=IMAGE, packages_to_install=MLFLOW_PKGS)
def promote(recall: float, min_recall: float, version: str, mlflow_uri: str) -> str:
    """지표가 기준을 넘으면 해당 버전에 alias production 을 지정한다 (롤백 = alias 를 이전 버전으로 이동)."""
    from mlflow import MlflowClient

    import mlflow

    mlflow.set_tracking_uri(mlflow_uri)
    if recall >= min_recall:
        MlflowClient().set_registered_model_alias("incident-detector", "production", version)
        return f"promoted v{version} (recall {recall:.3f} >= {min_recall})"
    return f"kept (recall {recall:.3f} < {min_recall})"


@dsl.pipeline(name="mts-demo-outage-detection", description="합성 텔레메트리로 장애 감지 모델 학습·평가·MLflow 등록 (데모)")
def demo_pipeline(
    minutes: int = 1950,
    outage_start: int = 600,
    outage_len: int = 15,
    contamination: float = 0.01,
    mlflow_uri: str = MLFLOW_URI,
    min_recall: float = 0.5,
):
    gen = generate_telemetry(minutes=minutes, outage_start=outage_start, outage_len=outage_len)
    train = train_detector(data=gen.outputs["data"], contamination=contamination, mlflow_uri=mlflow_uri)
    ev = evaluate(
        data=gen.outputs["data"], model=train.outputs["model"], mlflow_uri=mlflow_uri, run_id=train.outputs["run_id"]
    )
    promote(recall=ev.outputs["Output"], min_recall=min_recall, version=train.outputs["version"], mlflow_uri=mlflow_uri)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:8090")
    ap.add_argument("--compile-only", action="store_true")
    a = ap.parse_args()
    from kfp import compiler

    compiler.Compiler().compile(demo_pipeline, "demo_detection.yaml")
    if not a.compile_only:
        c = client.Client(host=a.host)
        run = c.create_run_from_pipeline_package(
            "demo_detection.yaml", arguments={}, experiment_name="mts-demo", run_name="demo-run-1"
        )
        print("run_id", run.run_id)
        res = c.wait_for_run_completion(run.run_id, timeout=1200)
        print("state", res.state)
