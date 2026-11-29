#!/usr/bin/env bash
# 정답 사건 생성 + 테스트 (python 컨테이너, 호스트 설치 없음)
set -euo pipefail
cd "$(dirname "$0")/.."
docker run --rm -v "$PWD":/work -w /work/backend -e PYTHONPATH=src python:3.12-slim bash -c "
  pip install -q pytest==8.3.3 &&
  python -m pytest -q tests/test_ground_truth.py tests/test_telemetry.py &&
  python -m mts_guardian.data_factory.ground_truth --out /work/data/generated ${*:-} &&
  python -m mts_guardian.data_factory.telemetry --in /work/data/generated/20261127_seed42
"
