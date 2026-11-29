"""수동 실행: Kubeflow Pipelines 에 재학습 파이프라인을 제출하고 완료를 기다린다.

역할 분담: Airflow 는 스케줄/트리거(언제 돌릴지), KFP 는 ML 파이프라인 실행(무엇을 돌릴지).
이미지에 포함된 컴파일된 파이프라인(/opt/airflow/pipelines/demo_detection.yaml)을 사용한다.
"""
from __future__ import annotations

from datetime import datetime

from airflow.sdk import Param, dag, task

KFP_HOST = "http://ml-pipeline.kubeflow.svc.cluster.local:8888"
PACKAGE = "/opt/airflow/pipelines/demo_detection.yaml"
EXPERIMENT = "mts-guardian-demo"


@dag(
    dag_id="trigger_kfp_retrain",
    schedule=None,  # 수동 트리거 (나중에 드리프트 감지 DAG 가 호출)
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["mts-guardian", "kfp"],
    params={
        "mlflow_uri": Param("http://mlflow.mlflow.svc.cluster.local:5000", type="string"),
        "min_recall": Param(0.5, type="number"),
    },
)
def trigger_kfp_retrain():
    @task
    def list_experiments() -> list[str]:
        import kfp

        client = kfp.Client(host=KFP_HOST)
        names = [e.display_name for e in (client.list_experiments().experiments or [])]
        print("experiments:", names)
        return names

    @task
    def submit_and_wait(_existing: list[str], params=None) -> dict:
        import kfp

        client = kfp.Client(host=KFP_HOST)
        arguments = {"mlflow_uri": params["mlflow_uri"], "min_recall": float(params["min_recall"])}
        print("arguments", arguments)
        run = client.create_run_from_pipeline_package(
            PACKAGE, arguments=arguments, experiment_name=EXPERIMENT, run_name="airflow-retrain",
            enable_caching=False,  # 캐시되면 MLflow 에 새 모델 버전이 등록되지 않는다
        )
        print("run_id", run.run_id)
        res = client.wait_for_run_completion(run.run_id, timeout=900)
        state = str(res.state)
        print("state", state)
        if state != "SUCCEEDED":
            raise RuntimeError(f"KFP run {run.run_id} ended in {state}")
        return {"run_id": run.run_id, "state": state}

    submit_and_wait(list_experiments())


trigger_kfp_retrain()
