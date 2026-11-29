#!/usr/bin/env bash
# MLflow 이미지(+psycopg2)를 빌드해 localhost:5001 에 푸시. 마지막 줄에 태그만 출력.
set -euo pipefail
cd "$(dirname "$0")"
VER="${MLFLOW_VERSION:-3.18.0}"
TAG="${TAG:-$VER-1}"
IMG="localhost:5001/mts-mlflow"
docker build -q --build-arg "MLFLOW_VERSION=$VER" -t "$IMG:$TAG" . >&2
docker push -q "$IMG:$TAG" >&2
echo "$TAG"
