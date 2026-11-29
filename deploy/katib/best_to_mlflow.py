"""Katib Experiment 의 최적 트라이얼(currentOptimalTrial)을 MLflow 실험 mts-detection-tuning 에 run 으로 기록.

실행 (WSL): ~/venvs/kfp/bin/python deploy/katib/best_to_mlflow.py [--experiment incident-detector-tuning]
MLflow 포트포워딩(8092)과 kubectl 접근이 필요하다.
"""
import argparse
import json
import subprocess

import mlflow


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default="incident-detector-tuning")
    ap.add_argument("--namespace", default="kubeflow")
    ap.add_argument("--mlflow-uri", default="http://127.0.0.1:8092")
    a = ap.parse_args()

    out = subprocess.run(
        ["kubectl", "--context", "kind-mts-guardian", "-n", a.namespace, "get", "experiment", a.experiment, "-o", "json"],
        check=True, capture_output=True, text=True,
    ).stdout
    status = json.loads(out)["status"]
    best = status["currentOptimalTrial"]
    params = {p["name"]: p["value"] for p in best["parameterAssignments"]}
    metrics = {}
    for m in best["observation"]["metrics"]:
        metrics[m["name"]] = float(m["latest"])

    mlflow.set_tracking_uri(a.mlflow_uri)
    mlflow.set_experiment("mts-detection-tuning")
    with mlflow.start_run(run_name=best["bestTrialName"]):
        mlflow.log_params({**params, "katib_experiment": a.experiment, "algorithm": "IsolationForest"})
        mlflow.log_metrics(metrics)
        mlflow.set_tag("trials_succeeded", str(status.get("trialsSucceeded", 0)))
    print("logged", best["bestTrialName"], params, metrics)


if __name__ == "__main__":
    main()
