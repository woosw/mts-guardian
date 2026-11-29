#!/usr/bin/env bash
# ml/tuning 트라이얼 이미지를 빌드해 localhost:5001/mts-katib-trial:<tag> 로 푸시. 마지막 줄에 태그만 출력.
set -euo pipefail
cd "$(dirname "$0")/../../ml/tuning"
TAG="${TAG:-0.1.0}"
IMG="localhost:5001/mts-katib-trial"
docker build -q -t "$IMG:$TAG" . >&2
docker push -q "$IMG:$TAG" >&2
echo "$TAG"
