#!/usr/bin/env bash
# 호스트에 Python 패키지를 설치하지 않고, 컨테이너 안에서 KFP SDK로 파이프라인을 제출한다.
# 사용: bash ml/run_in_docker.sh ml/pipelines/demo_detection.py [인자...]
# 전제: deploy/kfp/ui.sh 로 localhost:8090 포트포워딩 중
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm --network host -v "$PWD":/work -w /tmp \
  -v mts-pip-cache:/root/.cache/pip \
  python:3.12-slim bash -c "pip install -q 'kfp==2.18.*' && python /work/$1 ${*:2}"
