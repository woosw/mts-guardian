#!/usr/bin/env bash
# 호스트 설치 없이 python:3.12-slim 에서 테스트(기본) 또는 로컬 실험(experiment)을 돌린다.
# 사용: bash ml/claim_anomaly/run_tests.sh [experiment]
set -euo pipefail
cd "$(dirname "$0")/../.."
CMD="python -m pytest -q ml/claim_anomaly/tests"
[ "${1:-}" = "experiment" ] && CMD="python ml/claim_anomaly/experiment.py"
docker run --rm -v "$PWD":/work -w /work -v mts-pip-cache:/root/.cache/pip \
  -e PYTHONPATH=/work/ml:/work/backend/src -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim bash -c \
  "pip install -q pandas==2.2.3 numpy==2.1.3 scikit-learn==1.5.2 pytest==8.3.4 && $CMD"
