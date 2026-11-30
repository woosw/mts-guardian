#!/usr/bin/env bash
# 학습 컴포넌트 이미지(mts-claim-ml)와 KServe predictor 이미지(mts-claim-predictor)를 빌드·푸시.
# 사용: bash ml/claim_anomaly/build.sh [태그]   (기본 0.1.0)
set -euo pipefail
cd "$(dirname "$0")/../.."
TAG="${1:-0.1.0}"
docker build -q -f ml/claim_anomaly/Dockerfile -t "localhost:5001/mts-claim-ml:$TAG" . >&2
docker push -q "localhost:5001/mts-claim-ml:$TAG" >&2
docker build -q -t "localhost:5001/mts-claim-predictor:$TAG" ml/claim_anomaly/serving >&2
docker push -q "localhost:5001/mts-claim-predictor:$TAG" >&2
echo "$TAG"
