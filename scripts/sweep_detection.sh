#!/usr/bin/env bash
# 장애 감지 설정 탐색 (로컬, ML 이미지 사용)
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=/work/backend/src \
  localhost:5001/mts-ml:0.3.1 python ml/analysis/sweep_detection.py
