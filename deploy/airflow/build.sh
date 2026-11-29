#!/usr/bin/env bash
# Airflow 이미지를 빌드해 localhost:5001 에 푸시하고, 마지막 줄에 태그만 출력한다.
# 1) ~/venvs/kfp 로 KFP 파이프라인을 YAML 로 컴파일 → airflow/pipelines/
# 2) docker build (컨텍스트 airflow/) → push
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
TAG="${TAG:-$(date +%Y%m%d-%H%M%S)}"
IMG="localhost:5001/mts-airflow"

mkdir -p airflow/pipelines
( cd airflow/pipelines && "$HOME/venvs/kfp/bin/python" "$ROOT/ml/pipelines/demo_detection.py" --compile-only ) >&2
ls airflow/pipelines >&2

docker build -q -t "$IMG:$TAG" -f airflow/Dockerfile airflow >&2
docker push -q "$IMG:$TAG" >&2
echo "$TAG"
