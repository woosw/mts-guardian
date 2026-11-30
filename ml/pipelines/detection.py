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

ML_IMAGE = "localhost:5001/mts-ml:0.3.1"  # scripts/build_datafactory.sh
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
    train_a: Input[Dataset], train_b: Input[Dataset],
    val_a: Input[Dataset], val_a_inc: Input[Dataset], val_b: Input[Dataset], val_b_inc: Input[Dataset],
    max_false_alarms: float, mlflow_uri: str, model: Output[Model], metrics: Output[Metrics],
) -> NamedTuple("TrainOut", [("run_id", str), ("detector", str), ("k", int)]):
    """기준선 → 후보(통계 z / Isolation Forest) × 연속 k분 → 검증일 2일에서 선택 → MLflow."""
    import json
    import pickle

    import mlflow
    import pandas as pd
    from sklearn.ensemble import IsolationForest

    from mts_guardian.detection.features import (
        FEATURES, add_features, binomial_z, build_baseline, debounce, detect, score)

    read = lambda p: pd.read_csv(p, keep_default_na=False)  # noqa: E731
    incs = lambda p: [json.loads(x) for x in open(p, encoding="utf-8")]  # noqa: E731
    a, b = read(train_a.path), read(train_b.path)
    base = build_baseline([a, b])
    X = add_features(pd.concat([a, b]), base)
    xv = add_features(pd.concat([read(val_a.path), read(val_b.path)]), base)
    vinc = incs(val_a_inc.path) + incs(val_b_inc.path)
    n_days = 2

    cands = [(f"zscore>{t}", {"type": "zscore", "threshold": t}, (binomial_z(xv) > t).astype(int))
             for t in [3, 4, 5, 6]]
    # 오류 z-점수 OR 응답시간 (서서히 느려지는 장애는 실패보다 지연이 먼저 커진다)
    for t in [3, 4, 5]:
        for lat in [1.0, 1.5]:
            det = {"type": "zscore", "threshold": t, "latency": lat, "min_req": 5}
            cands.append((f"zscore>{t}+p95>{lat}", det, detect(xv, det)))
    for c in [0.005, 0.01, 0.02, 0.03, 0.05]:
        m = IsolationForest(n_estimators=200, contamination=c, random_state=0).fit(X[FEATURES])
        cands.append((f"iforest c={c}", {"type": "iforest", "model": m, "contamination": c},
                      (m.predict(xv[FEATURES]) == -1).astype(int)))

    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("mts-detection")
    best, trials = None, []
    with mlflow.start_run(run_name="detection-tod") as run:
        for name, det, raw in cands:
            for k in [1, 2, 3]:
                r = score(xv, debounce(xv, raw, k), vinc)
                r["false_alarms_per_day"] /= n_days
                trials.append({"detector": name, "k": k, **r})
                ok = r["false_alarms_per_day"] <= max_false_alarms
                key = (ok, r["incident_recall"], -r["false_alarms_per_day"], -r["mttd_minutes_mean"])
                if best is None or key > best[0]:
                    best = (key, name, det, k, r)
        _, name, det, k, r = best
        mlflow.log_params({"detector": name, "k": k, "features": ",".join(FEATURES),
                           "max_false_alarms": max_false_alarms, "val_days": n_days,
                           "val_incidents": len(vinc)})
        mlflow.log_metrics({f"val_{n}": x for n, x in r.items()})
        mlflow.log_dict({"trials": trials}, "selection_trials.json")
        with open(model.path, "wb") as f:
            pickle.dump({"detector": det, "baseline": base, "k": k, "features": FEATURES}, f)
        run_id = run.info.run_id
    for n, x in r.items():
        metrics.log_metric(f"val_{n}", round(x, 4))
    metrics.log_metric("chosen_k", k)
    model.metadata["detector"] = name
    return run_id, name, k


@dsl.component(base_image=ML_IMAGE)
def evaluate(test_a: Input[Dataset], test_a_inc: Input[Dataset],
             test_b: Input[Dataset], test_b_inc: Input[Dataset], model: Input[Model],
             mlflow_uri: str, run_id: str, metrics: Output[Metrics]
             ) -> NamedTuple("EvalOut", [("recall", float), ("false_alarms", float)]):
    """시험일 2일(선택에 안 쓴 날) 최종 점수."""
    import json
    import pickle

    import mlflow
    import pandas as pd

    from mts_guardian.detection.features import add_features, debounce, detect, score

    with open(model.path, "rb") as f:
        bundle = pickle.load(f)
    read = lambda p: pd.read_csv(p, keep_default_na=False)  # noqa: E731
    x = add_features(pd.concat([read(test_a.path), read(test_b.path)]), bundle["baseline"])
    raw = detect(x, bundle["detector"])
    inc = [json.loads(s) for p in (test_a_inc.path, test_b_inc.path) for s in open(p, encoding="utf-8")]
    r = score(x, debounce(x, raw, bundle["k"]), inc)
    r["false_alarms_per_day"] /= 2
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

    class TodDetector(mlflow.pyfunc.PythonModel):
        """입력: 분×기능×통신사 집계(coarsen 결과). 출력: 행별 경보 0/1.
        서빙 환경에 mts_guardian 패키지가 있어야 한다 (mts-ml 이미지)."""

        def load_context(self, context):
            with open(context.artifacts["bundle"], "rb") as f:
                self.b = pickle.load(f)

        def predict(self, context, df):
            from mts_guardian.detection.features import add_features, debounce, detect

            x = add_features(df, self.b["baseline"])
            return debounce(x, detect(x, self.b["detector"]), self.b["k"])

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
    customers: int = 3000, incidents: int = 6,
    min_recall: float = 0.8, max_false_alarms: float = 3.0, mlflow_uri: str = MLFLOW_URI,
):
    days = {}
    for role, day, seed in [("train-a", "2026-11-17", 42), ("train-b", "2026-11-18", 45),
                            ("val-a", "2026-11-19", 44), ("val-b", "2026-11-20", 46),
                            ("test-a", "2026-11-23", 43), ("test-b", "2026-11-24", 47)]:
        t = make_day(day=day, seed=seed, customers=customers, incidents=incidents)
        t.set_display_name(f"{role}: 정답 사건 + 텔레메트리")
        days[role] = t
    f = lambda r: days[r].outputs["features"]  # noqa: E731
    i = lambda r: days[r].outputs["incidents_out"]  # noqa: E731
    tr = train_select(train_a=f("train-a"), train_b=f("train-b"),
                      val_a=f("val-a"), val_a_inc=i("val-a"), val_b=f("val-b"), val_b_inc=i("val-b"),
                      max_false_alarms=max_false_alarms, mlflow_uri=mlflow_uri)
    ev = evaluate(test_a=f("test-a"), test_a_inc=i("test-a"), test_b=f("test-b"),
                  test_b_inc=i("test-b"), model=tr.outputs["model"], mlflow_uri=mlflow_uri,
                  run_id=tr.outputs["run_id"])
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
