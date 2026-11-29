#!/usr/bin/env bash
# 백엔드 테스트 전체 (ML 이미지와 같은 라이브러리 버전, 호스트 설치 없음)
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/work -w /work/backend -e PYTHONPATH=src \
  -v mts-pip-cache:/root/.cache/pip python:3.12-slim bash -c "
  pip install -q pytest==8.3.3 pandas==2.2.3 numpy==2.1.3 scikit-learn==1.5.2 &&
  python -m pytest -q ${*:-tests}
"
