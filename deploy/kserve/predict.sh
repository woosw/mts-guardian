#!/usr/bin/env bash
# 예측 호출 (포트포워딩 8093 필요: bash deploy/kserve/ui.sh).  사용: bash predict.sh [요청.json]
cd "$(dirname "$0")"
curl -s -X POST -H 'Content-Type: application/json' \
  -d @"${1:-sample.json}" http://127.0.0.1:8093/v1/models/incident-detector:predict
echo
