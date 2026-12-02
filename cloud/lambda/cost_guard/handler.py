"""비용 안전장치: EKS 노드 그룹을 0대로 줄이고, 켜져 있는 Databricks 클러스터를 종료한다.

트리거: EventBridge 스케줄(매일 밤) · 예산 경보 SNS.
의존성: 표준 라이브러리 + boto3(Lambda 런타임 기본 포함).
"""
import json
import os
import urllib.request

import boto3

eks = boto3.client("eks")
ssm = boto3.client("ssm")


def log(**kw):
    print(json.dumps(kw, ensure_ascii=False, default=str))


def scale_eks_to_zero(cluster: str, nodegroup: str) -> str:
    try:
        ng = eks.describe_nodegroup(clusterName=cluster, nodegroupName=nodegroup)["nodegroup"]
    except eks.exceptions.ResourceNotFoundException:
        return "no-cluster"
    sc = ng["scalingConfig"]
    if sc["desiredSize"] == 0:
        return "already-zero"
    eks.update_nodegroup_config(
        clusterName=cluster,
        nodegroupName=nodegroup,
        scalingConfig={"minSize": 0, "maxSize": max(1, sc["maxSize"]), "desiredSize": 0},
    )
    return f"scaled {sc['desiredSize']}->0"


def dbx(host: str, token: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{host.rstrip('/')}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def stop_databricks_clusters(host: str, token_param: str) -> list[str]:
    token = ssm.get_parameter(Name=token_param, WithDecryption=True)["Parameter"]["Value"]
    stopped = []
    for c in dbx(host, token, "GET", "/api/2.1/clusters/list").get("clusters", []):
        if c.get("state") in ("RUNNING", "PENDING", "RESIZING"):
            dbx(host, token, "POST", "/api/2.1/clusters/delete", {"cluster_id": c["cluster_id"]})
            stopped.append(c.get("cluster_name", c["cluster_id"]))
    return stopped


def handler(event, context):
    source = "budget-sns" if "Records" in event else "schedule"
    result = {"source": source}
    try:
        result["eks"] = scale_eks_to_zero(os.environ["EKS_CLUSTER"], os.environ["EKS_NODEGROUP"])
    except Exception as e:  # 한쪽이 실패해도 다른 쪽은 계속
        result["eks_error"] = repr(e)
    host = os.environ.get("DATABRICKS_HOST", "")
    if host:
        try:
            result["databricks_stopped"] = stop_databricks_clusters(host, os.environ["TOKEN_PARAM"])
        except Exception as e:
            result["databricks_error"] = repr(e)
    log(**result)
    return result
