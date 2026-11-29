#!/usr/bin/env bash
# Playwright 컨테이너로 KFP UI 스크린샷을 docs/images 에 저장 (호스트 설치 없음)
# 전제: deploy/kfp/ui.sh 로 localhost:8090 포트포워딩 중
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p docs/images
docker run --rm --network host -v "$PWD":/work -w /work \
  mcr.microsoft.com/playwright/python:v1.49.1-noble \
  bash -c "pip install -q playwright==1.49.1 && python docs/capture/capture_kfp.py $1"
