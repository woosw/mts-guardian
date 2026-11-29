#!/usr/bin/env bash
# 데이터 공장 이미지를 빌드해 kind 로컬 저장소(localhost:5001)에 올린다.
# 클러스터 안에서도 같은 이름 localhost:5001/... 로 받는다 (deploy/kind/up.sh 의 certs.d 설정).
set -euo pipefail
cd "$(dirname "$0")/../backend"
TAG="${1:-0.1.0}"
IMG="localhost:5001/mts-datafactory:${TAG}"
docker build -f Dockerfile.datafactory -t "$IMG" .
docker push "$IMG"
echo "pushed $IMG"
# ML 컴포넌트 이미지 (pandas·sklearn·mlflow 고정 버전 포함)
ML_IMG="localhost:5001/mts-ml:${TAG}"
docker build -f Dockerfile.ml -t "$ML_IMG" .
docker push "$ML_IMG"
echo "pushed $ML_IMG"
