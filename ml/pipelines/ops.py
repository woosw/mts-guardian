"""파이프라인 사이 연결 컴포넌트 (손으로 하던 단계 자동화).

- katib_best: Katib Experiment 의 currentOptimalTrial 을 읽어 학습 단계에 값으로 넘기고 MLflow 에도 남긴다
  (예전 deploy/katib/best_to_mlflow.py 를 손으로 돌리던 일).
- kserve_rollout: register_promote 가 production 별칭을 옮겼을 때만 InferenceService predictor 어노테이션을
  바꿔 새 파드가 별칭을 다시 읽게 하고 Ready 까지 기다린다 (예전 deploy/kserve/restart.sh).

둘 다 파드의 서비스계정 토큰으로 쿠버네티스 API 를 표준 라이브러리(urllib)로 부른다. 권한은 deploy/kfp/rbac.yaml.
"""
from typing import NamedTuple

from kfp import dsl

OPS_IMAGE = "localhost:5001/mts-ml:0.3.1"  # mlflow 가 들어 있는 이미지면 된다
MLFLOW_URI_DEFAULT = "http://mlflow.mlflow.svc.cluster.local:5000"


@dsl.component(base_image=OPS_IMAGE)
def katib_best(experiment: str, namespace: str, mlflow_uri: str
               ) -> NamedTuple("KatibBest", [("found", bool), ("trial", str), ("n_estimators", int),
                                             ("contamination", float), ("max_samples", float)]):
    """Experiment 가 없거나 최적 트라이얼이 없으면 found=False (학습은 Katib 후보 없이 진행)."""
    import json
    import ssl
    import urllib.error
    import urllib.request

    sa = "/var/run/secrets/kubernetes.io/serviceaccount"
    empty = (False, "", 0, 0.0, 0.0)
    if not experiment:
        return empty
    url = (f"https://kubernetes.default.svc/apis/kubeflow.org/v1beta1/namespaces/{namespace}"
           f"/experiments/{experiment}")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + open(f"{sa}/token").read()})
    try:
        with urllib.request.urlopen(req, context=ssl.create_default_context(cafile=f"{sa}/ca.crt"),
                                    timeout=20) as r:
            status = json.load(r).get("status", {})
    except urllib.error.HTTPError as e:
        print("katib experiment unavailable:", e.code)
        return empty
    best = status.get("currentOptimalTrial") or {}
    if not best.get("bestTrialName"):
        print("no optimal trial yet")
        return empty
    p = {x["name"]: x["value"] for x in best["parameterAssignments"]}
    metrics = {m["name"]: float(m["latest"]) for m in best["observation"]["metrics"]}

    import mlflow
    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment("mts-detection-tuning")
    trial = best["bestTrialName"]
    seen = mlflow.search_runs(filter_string=f"tags.katib_trial = '{trial}'", max_results=1)
    if seen.empty:  # 같은 최적 트라이얼은 한 번만 기록
        with mlflow.start_run(run_name=trial):
            mlflow.log_params({**p, "katib_experiment": experiment, "algorithm": "IsolationForest"})
            mlflow.log_metrics(metrics)
            mlflow.set_tags({"katib_trial": trial, "trials_succeeded": str(status.get("trialsSucceeded", 0))})
    print("katib best", trial, p, metrics)
    return True, trial, int(p["n_estimators"]), float(p["contamination"]), float(p["max_samples"])


@dsl.component(base_image=OPS_IMAGE)
def kserve_rollout(promote_result: str, isvc: str, namespace: str, timeout_s: int = 300) -> str:
    """promote_result 가 'promoted' 로 시작할 때만 predictor 를 갱신한다. isvc 가 비면 건너뛴다."""
    import json
    import ssl
    import time
    import urllib.request

    if not isvc or not promote_result.startswith("promoted"):
        print("skip rollout:", promote_result)
        return "skipped"
    sa = "/var/run/secrets/kubernetes.io/serviceaccount"
    ctx = ssl.create_default_context(cafile=f"{sa}/ca.crt")
    hdr = {"Authorization": "Bearer " + open(f"{sa}/token").read()}
    url = (f"https://kubernetes.default.svc/apis/serving.kserve.io/v1beta1/namespaces/{namespace}"
           f"/inferenceservices/{isvc}")

    def call(method: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        h = {**hdr, "Content-Type": "application/merge-patch+json"} if body is not None else hdr
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        with urllib.request.urlopen(req, context=ctx, timeout=20) as r:
            return json.load(r)

    stamp = str(int(time.time()))
    before = call("GET")["metadata"].get("generation", 0)
    gen = call("PATCH", {"spec": {"predictor": {"annotations": {"mts/restartedAt": stamp}}}})["metadata"]["generation"]
    print(f"patched {namespace}/{isvc} generation {before} -> {gen}")
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(5)
        st = call("GET").get("status", {})
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in st.get("conditions", []))
        if ready and st.get("observedGeneration", 0) >= gen:
            return f"rolled out {isvc} ({stamp})"
    raise RuntimeError(f"{isvc} not Ready within {timeout_s}s")
