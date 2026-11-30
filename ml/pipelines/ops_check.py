"""연결 컴포넌트(ops.py)만 짧게 돌려 보는 점검 파이프라인.

katib_best → Katib 최적값 읽기 + MLflow 기록, kserve_rollout → 지정한 ISVC predictor 갱신.
실행: bash ml/run_in_docker.sh ml/pipelines/ops_check.py --host http://127.0.0.1:8090 --isvc claim-anomaly
"""
import argparse

from kfp import client, compiler, dsl

from ops import MLFLOW_URI_DEFAULT, katib_best, kserve_rollout  # noqa: F401


@dsl.pipeline(name="mts-ops-check", description="Katib→학습 값 전달, 승격→KServe 갱신 연결 점검")
def ops_check(katib_experiment: str = "incident-detector-tuning", isvc: str = "claim-anomaly",
              promote_result: str = "promoted ops-check", mlflow_uri: str = MLFLOW_URI_DEFAULT):
    kb = katib_best(experiment=katib_experiment, namespace="kubeflow", mlflow_uri=mlflow_uri)
    kb.set_caching_options(False)
    ro = kserve_rollout(promote_result=promote_result, isvc=isvc, namespace="serving")
    ro.set_caching_options(False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:8090")
    ap.add_argument("--isvc", default="claim-anomaly")
    a = ap.parse_args()
    compiler.Compiler().compile(ops_check, "ops_check.yaml")
    c = client.Client(host=a.host)
    run = c.create_run_from_pipeline_package("ops_check.yaml", arguments={"isvc": a.isvc},
                                             experiment_name="mts-ops", run_name="ops-check")
    print("run_id", run.run_id, flush=True)
    print("state", c.wait_for_run_completion(run.run_id, timeout=900).state, flush=True)
