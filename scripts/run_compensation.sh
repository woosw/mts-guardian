#!/usr/bin/env bash
# 정답 사건 폴더에 기록 대조 + 보상 규칙 엔진 실행 (표준 라이브러리만, 호스트 설치 없음)
# 사용: scripts/run_compensation.sh [날짜] [seed]
set -euo pipefail
cd "$(dirname "$0")/.."
D="${1:-2026-11-27}"; S="${2:-42}"
DIR="data/generated/${D//-/}_seed${S}"
docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=backend/src python:3.12-slim bash -c "
  [ -f $DIR/claims.jsonl ] || python -m mts_guardian.data_factory.ground_truth --date $D --seed $S --out data/generated >/dev/null
  python -m mts_guardian.compensation.run $DIR
"
