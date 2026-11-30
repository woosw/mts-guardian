"""청구 이상 점수 파이프라인 (claim-anomaly).

- 날짜 단위 분할: 학습 6일 / 검증 2일(후보 선택) / 시험 2일(최종 점수). 날짜·시드가 세트마다 다르다.
- 기준선(rule_score)과 모델을 같은 지표(PR-AUC, 상위 k 정밀도)로 MLflow 에 기록한다.
- 등록: claim-anomaly → staging. 시험 PR-AUC 가 기준선보다 높고 min_pr_auc 이상이면 production.
- 점수는 검토 순서에만 쓴다. 보상 금액은 규칙 엔진이 기록 기준으로 정한다.

실행: bash ml/run_in_docker.sh ml/pipelines/claim_anomaly.py --host http://127.0.0.1:8090
"""
import argparse
from typing import NamedTuple

from kfp import client, dsl
from kfp.dsl import Dataset, Input, Metrics, Model, Output

try:
    from ops import kserve_rollout
except ImportError:
    from ml.pipelines.ops import kserve_rollout

ML_IMAGE = "localhost:5001/mts-claim-ml:0.1.2"  # ml/claim_anomaly/build.sh
MLFLOW_URI = "http://mlflow.mlflow.svc.cluster.local:5000"
MODEL_NAME = "claim-anomaly"
SPLITS = {  # ml/claim_anomaly/experiment.py 와 같다
    "train": "2026-11-02:11,2026-11-03:12,2026-11-04:13,2026-11-05:14,2026-11-06:15,2026-11-09:16",
    "val": "2026-11-10:21,2026-11-11:22",
    "test": "2026-11-12:31,2026-11-13:32",
}


@dsl.component(base_image=ML_IMAGE)
def make_split(spec: str, customers: int, incidents: int, rows: Output[Dataset]):
    """날짜:시드 목록 → 청구별 입력값 + 라벨 CSV."""
    import pandas as pd

    from claim_anomaly.dataset import split_rows

    df = pd.DataFrame(split_rows(spec, customers, incidents))
    df.to_csv(rows.path, index=False)
    rows.metadata.update({"spec": spec, "rows": len(df), "suspicious": int(df.suspicious.sum())})


@dsl.component(base_image=ML_IMAGE)
def train_select(train: Input[Dataset], val: Input[Dataset], mlflow_uri: str,
                 model: Output[Model], metrics: Output[Metrics]
                 ) -> NamedTuple("TrainOut", [("run_id", str), ("candidate", str)]):
    """후보 학습 → 검증 PR-AUC 로 선택 → MLflow (기준선 검증 지표도 같이)."""
    import pickle

    import mlflow
    import pandas as pd

    from claim_anomaly.features import FEATURES
    from claim_anomaly.train import fit_select, metrics as calc

    tr, va = pd.read_csv(train.path), pd.read_csv(val.path)
    name, m, r, trials = fit_select(tr, va)
    base = calc(va.suspicious, va.rule_score)
    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("mts-claim-anomaly")
    with mlflow.start_run(run_name="claim-anomaly") as run:
        mlflow.log_params({"candidate": name, "features": ",".join(FEATURES), "train_rows": len(tr),
                           "val_rows": len(va), "label": "truth_label == false"})
        mlflow.log_metrics({f"val_{k}": v for k, v in r.items()})
        mlflow.log_metrics({f"val_baseline_{k}": v for k, v in base.items()})
        mlflow.log_dict({"trials": trials}, "selection_trials.json")
        run_id = run.info.run_id
    with open(model.path, "wb") as f:
        pickle.dump(m, f)
    for k, v in r.items():
        metrics.log_metric(f"val_{k}", round(float(v), 4))
    model.metadata["candidate"] = name
    return run_id, name


@dsl.component(base_image=ML_IMAGE)
def evaluate(test: Input[Dataset], model: Input[Model], mlflow_uri: str, run_id: str,
             metrics: Output[Metrics]
             ) -> NamedTuple("EvalOut", [("pr_auc", float), ("baseline_pr_auc", float)]):
    """시험 세트(선택에 안 쓴 날)에서 모델 vs 기준선."""
    import pickle

    import mlflow
    import pandas as pd

    from claim_anomaly.train import metrics as calc, score

    te = pd.read_csv(test.path)
    with open(model.path, "rb") as f:
        m = pickle.load(f)
    r, b = calc(te.suspicious, score(m, te)), calc(te.suspicious, te.rule_score)
    mlflow.set_tracking_uri(mlflow_uri)
    with mlflow.start_run(run_id=run_id):
        mlflow.log_metrics({f"test_{k}": v for k, v in r.items()})
        mlflow.log_metrics({f"test_baseline_{k}": v for k, v in b.items()})
    for k in ("pr_auc", "p_at_20", "p_at_50", "p_at_10pct"):
        metrics.log_metric(f"test_{k}", round(r[k], 4))
        metrics.log_metric(f"test_baseline_{k}", round(b[k], 4))
    return r["pr_auc"], b["pr_auc"]


@dsl.component(base_image=ML_IMAGE)
def register_promote(model: Input[Model], run_id: str, pr_auc: float, baseline_pr_auc: float,
                     min_pr_auc: float, mlflow_uri: str) -> str:
    """sklearn flavor 로 등록 → staging. 기준선보다 낫고 min_pr_auc 이상이면 production."""
    import pickle

    import mlflow
    import mlflow.sklearn
    from mlflow import MlflowClient

    from claim_anomaly.features import FEATURES

    name = "claim-anomaly"
    with open(model.path, "rb") as f:
        m = pickle.load(f)
    mlflow.set_tracking_uri(mlflow_uri)
    with mlflow.start_run(run_id=run_id):
        mlflow.sklearn.log_model(m, name="model", registered_model_name=name,
                                 serialization_format="cloudpickle")
    c = MlflowClient()
    vs = c.search_model_versions(f"name='{name}' and run_id='{run_id}'")
    version = str(max(int(v.version) for v in vs))
    c.set_model_version_tag(name, version, "features", ",".join(FEATURES))  # predictor 가 순서를 읽는다
    c.set_registered_model_alias(name, "staging", version)
    msg = f"v{version} (test PR-AUC {pr_auc:.4f} vs baseline {baseline_pr_auc:.4f})"
    if pr_auc > baseline_pr_auc and pr_auc >= min_pr_auc:
        c.set_registered_model_alias(name, "production", version)
        return "promoted " + msg
    return "kept staging " + msg


@dsl.pipeline(name="mts-claim-anomaly",
              description="청구 이상 점수: 날짜 분할 학습/검증/시험, 기준선 비교, 검토 우선순위용")
def claim_anomaly_pipeline(customers: int = 5000, incidents: int = 4, min_pr_auc: float = 0.7,
                           mlflow_uri: str = MLFLOW_URI, serving_isvc: str = "claim-anomaly"):
    s = {}
    for role, spec in SPLITS.items():
        t = make_split(spec=spec, customers=customers, incidents=incidents)
        t.set_display_name(f"{role}: 청구 입력값")
        s[role] = t.outputs["rows"]
    tr = train_select(train=s["train"], val=s["val"], mlflow_uri=mlflow_uri)
    ev = evaluate(test=s["test"], model=tr.outputs["model"], mlflow_uri=mlflow_uri,
                  run_id=tr.outputs["run_id"])
    rp = register_promote(model=tr.outputs["model"], run_id=tr.outputs["run_id"],
                          pr_auc=ev.outputs["pr_auc"], baseline_pr_auc=ev.outputs["baseline_pr_auc"],
                          min_pr_auc=min_pr_auc, mlflow_uri=mlflow_uri)
    # production 으로 승격됐을 때만 predictor 가 새 별칭을 읽도록 갱신 (예전 손 재시작 대체)
    ro = kserve_rollout(promote_result=rp.output, isvc=serving_isvc, namespace="serving")
    ro.set_display_name("KServe predictor 갱신").set_caching_options(False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:8090")
    ap.add_argument("--compile-only", action="store_true")
    ap.add_argument("--run-name", default="claim-anomaly-1")
    a = ap.parse_args()
    from kfp import compiler

    compiler.Compiler().compile(claim_anomaly_pipeline, "claim_anomaly.yaml")
    if not a.compile_only:
        c = client.Client(host=a.host)
        run = c.create_run_from_pipeline_package(
            "claim_anomaly.yaml", arguments={}, experiment_name="mts-claim-anomaly", run_name=a.run_name)
        print("run_id", run.run_id, flush=True)
        res = c.wait_for_run_completion(run.run_id, timeout=2400)
        print("state", res.state, flush=True)
