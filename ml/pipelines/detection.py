"""장애 감지 파이프라인 v2 (데이터 공장 텔레메트리 + 시간대 기준선 + 오경보 상한).

v1 결과: 장애 재현율 1.0, 오경보 50건/일 → 운영 불가인데도 승격됨.
v2 변경:
- 날짜 4개: 학습일 2개(기준선 + 모델), 검증일 1개(설정 선택), 시험일 1개(최종 점수)
- 입력: 평소 같은 시각 대비 값 (mts_guardian.detection.features)
- 검증일에서 contamination × 연속 k분 조합을 고른다: 오경보 상한 안에서 재현율 최대
- 승격 조건: 시험일 재현율 >= min_recall AND 오경보 <= max_false_alarms
- 입력 형식이 v1(3개 입력)과 달라서 모델 이름을 incident-detector-tod 로 분리
  (기존 incident-detector 를 쓰는 예측 서버·Katib 를 깨지 않음)

실행: bash ml/run_in_docker.sh ml/pipelines/detection.py --host http://127.0.0.1:8090
"""
import argparse
from typing import NamedTuple

from kfp import client, dsl
from kfp.dsl import Dataset, Input, Metrics, Model, Output

ML_IMAGE = "localhost:5001/mts-ml:0.1.0"  # scripts/build_datafactory.sh
MLFLOW_URI = "http://mlflow.mlflow.svc.cluster.local:5000"
MODEL_NAME = "incident-detector-tod"


@dsl.component(base_image=ML_IMAGE)
def make_day(day: str, seed: int, customers: int, incidents: int,
             features: Output[Dataset], incidents_out: Output[Dataset]):
    """정답 사건 → 텔레메트리 → 분×기능×통신사 로 묶기."""
    import shutil
    import tempfile
    from datetime import date
    from pathlib import Path

    import pandas as pd

    from mts_guardian.data_factory import ground_truth as gt
    from mts_guardian.data_factory import telemetry as tm
    from mts_guardian.detection.features import coarsen

    d = date.fromisoformat(day)
    folder = gt.write(gt.generate(d, seed, customers, incidents), Path(tempfile.mkdtemp()), d, seed)
    rows = tm.aggregate(tm.derive_events(folder, seed), tm._load(folder, "incidents"))
    coarsen(pd.DataFrame(rows).fillna("")).to_csv(features.path, index=False)
    shutil.copy(folder / "incidents.jsonl", incidents_out.path)
    features.metadata.update({"day": day, "seed": seed})


@dsl.component(base_image=ML_IMAGE)
def train_select(
    train_a: Input[Dataset], train_b: Input[Dataset], val: Input[Dataset], val_incidents: Input[Dataset],
    max_false_alarms: float, mlflow_uri: str, model: Output[Model], metrics: Output[Metrics],
) -> NamedTuple("TrainOut", [("run_id", str), ("contamination", float), ("k", int)]):
    """기준선 만들기 → 후보 조합 학습 → 검증일에서 선택 → MLflow 에 기록."""
    import json
    import pickle

    import mlflow
    import pandas as pd
    from sklearn.ensemble import IsolationForest

    from mts_guardian.detection.features import FEATURES, add_features, build_baseline, debounce, score

    read = lambda p: pd.read_csv(p, keep_default_na=False)  # noqa: E731
    a, b, v = read(train_a.path), read(train_b.path), read(val.path)
    base = build_baseline([a, b])
    X = pd.concat([add_features(a, base), add_features(b, base)])
    xv = add_features(v, base)
    vinc = [json.loads(x) for x in open(val_incidents.path, encoding="utf-8")]

    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("mts-detection")
    best, trials = None, []
    with mlflow.start_run(run_name="detection-tod") as run:
        for c in [0.002, 0.005, 0.01, 0.02, 0.03]:
            m = IsolationForest(n_estimators=200, contamination=c, random_state=0).fit(X[FEATURES])
            raw = (m.predict(xv[FEATURES]) == -1).astype(int)
            for k in [1, 2, 3]:
                r = score(xv, debounce(xv, raw, k), vinc)
                trials.append({"contamination": c, "k": k, **r})
                ok = r["false_alarms_per_day"] <= max_false_alarms
                key = (ok, r["incident_recall"], -r["false_alarms_per_day"], -r["mttd_minutes_mean"])
                if best is None or key > best[0]:
                    best = (key, c, k, m, r)
        _, c, k, m, r = best
        mlflow.log_params({"algorithm": "IsolationForest", "contamination": c, "k": k,
                           "features": ",".join(FEATURES), "max_false_alarms": max_false_alarms})
        mlflow.log_metrics({f"val_{n}": x for n, x in r.items()})
        mlflow.log_dict({"trials": trials}, "selection_trials.json")
        with open(model.path, "wb") as f:
            pickle.dump({"model": m, "baseline": base, "k": k, "features": FEATURES}, f)
        run_id = run.info.run_id
    for n, x in r.items():
        metrics.log_metric(f"val_{n}", round(x, 4))
    metrics.log_metric("chosen_contamination", c)
    metrics.log_metric("chosen_k", k)
    return run_id, c, k


@dsl.component(base_image=ML_IMAGE)
def evaluate(test: Input[Dataset], test_incidents: Input[Dataset], model: Input[Model],
             mlflow_uri: str, run_id: str, metrics: Output[Metrics]
             ) -> NamedTuple("EvalOut", [("recall", float), ("false_alarms", float)]):
    """시험일(선택에 안 쓴 날) 최종 점수."""
    import json
    import pickle

    import mlflow
    import pandas as pd

    from mts_guardian.detection.features import add_features, debounce, score

    with open(model.path, "rb") as f:
        bundle = pickle.load(f)
    x = add_features(pd.read_csv(test.path, keep_default_na=False), bundle["baseline"])
    raw = (bundle["model"].predict(x[bundle["features"]]) == -1).astype(int)
    inc = [json.loads(s) for s in open(test_incidents.path, encoding="utf-8")]
    r = score(x, debounce(x, raw, bundle["k"]), inc)
    for n, v in r.items():
        metrics.log_metric(f"test_{n}", round(v, 4))
    mlflow.set_tracking_uri(mlflow_uri)
    with mlflow.start_run(run_id=run_id):
        mlflow.log_metrics({f"test_{n}": v for n, v in r.items()})
    return r["incident_recall"], r["false_alarms_per_day"]


@dsl.component(base_image=ML_IMAGE)
def register_promote(model: Input[Model], run_id: str, recall: float, false_alarms: float,
                     min_recall: float, max_false_alarms: float, mlflow_uri: str) -> str:
    """기준선·k 를 포함한 묶음을 pyfunc 로 등록 → staging. 두 기준 모두 통과해야 production."""
    import pickle

    import mlflow
    from mlflow import MlflowClient

    from mts_guardian.detection.features import add_features, debounce  # noqa: F401

    class TodDetector(mlflow.pyfunc.PythonModel):
        def load_context(self, context):
            with open(context.artifacts["bundle"], "rb") as f:
                self.b = pickle.load(f)

        def predict(self, context, df):
            x = add_features(df, self.b["baseline"])
            raw = (self.b["model"].predict(x[self.b["features"]]) == -1).astype(int)
            return debounce(x, raw, self.b["k"])

    mlflow.set_tracking_uri(mlflow_uri)
    with mlflow.start_run(run_id=run_id):
        mlflow.pyfunc.log_model(name="model", python_model=TodDetector(),
                                artifacts={"bundle": model.path}, registered_model_name="incident-detector-tod")
    c = MlflowClient()
    vs = c.search_model_versions(f"name='incident-detector-tod' and run_id='{run_id}'")
    version = str(max(int(v.version) for v in vs))
    c.set_registered_model_alias("incident-detector-tod", "staging", version)
    if recall >= min_recall and false_alarms <= max_false_alarms:
        c.set_registered_model_alias("incident-detector-tod", "production", version)
        return f"promoted v{version} (recall {recall:.2f}, false alarms {false_alarms:.0f}/day)"
    return f"kept staging v{version} (recall {recall:.2f}, false alarms {false_alarms:.0f}/day)"


@dsl.pipeline(name="mts-outage-detection",
              description="데이터 공장 텔레메트리 + 시간대 기준선. 검증일에서 설정 선택, 시험일 평가, 재현율·오경보 기준 승격")
def detection_pipeline(
    customers: int = 3000, incidents: int = 3,
    min_recall: float = 0.66, max_false_alarms: float = 5.0, mlflow_uri: str = MLFLOW_URI,
):
    days = {}
    for role, day, seed in [("train-a", "2026-11-24", 42), ("train-b", "2026-11-25", 45),
                            ("val", "2026-11-26", 44), ("test", "2026-11-27", 43)]:
        t = make_day(day=day, seed=seed, customers=customers, incidents=incidents)
        t.set_display_name(f"{role}: 정답 사건 + 텔레메트리")
        days[role] = t
    tr = train_select(train_a=days["train-a"].outputs["features"],
                      train_b=days["train-b"].outputs["features"],
                      val=days["val"].outputs["features"],
                      val_incidents=days["val"].outputs["incidents_out"],
                      max_false_alarms=max_false_alarms, mlflow_uri=mlflow_uri)
    ev = evaluate(test=days["test"].outputs["features"],
                  test_incidents=days["test"].outputs["incidents_out"],
                  model=tr.outputs["model"], mlflow_uri=mlflow_uri, run_id=tr.outputs["run_id"])
    register_promote(model=tr.outputs["model"], run_id=tr.outputs["run_id"],
                     recall=ev.outputs["recall"], false_alarms=ev.outputs["false_alarms"],
                     min_recall=min_recall, max_false_alarms=max_false_alarms, mlflow_uri=mlflow_uri)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:8090")
    ap.add_argument("--compile-only", action="store_true")
    ap.add_argument("--run-name", default="detection-tod-1")
    a = ap.parse_args()
    from kfp import compiler

    compiler.Compiler().compile(detection_pipeline, "detection.yaml")
    if not a.compile_only:
        c = client.Client(host=a.host)
        run = c.create_run_from_pipeline_package(
            "detection.yaml", arguments={}, experiment_name="mts-detection", run_name=a.run_name)
        print("run_id", run.run_id, flush=True)
        res = c.wait_for_run_completion(run.run_id, timeout=2400)
        print("state", res.state, flush=True)
