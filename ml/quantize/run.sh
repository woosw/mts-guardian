#!/usr/bin/env bash
# bge-m3 양자화 실험 (ML 이미지 0.4.1, HF 캐시 볼륨 mts-hf-cache 에 ONNX 결과 저장)
# 사용: bash ml/quantize/run.sh build     # 이미지 빌드·푸시
#       bash ml/quantize/run.sh export    # ONNX fp32 내보내기 + int8 양자화 (수 분, 메모리 약 8GB)
#       bash ml/quantize/run.sh bench     # 원본 vs ONNX fp32 vs int8 비교 → ml/quantize/results.json
set -euo pipefail
cd "$(dirname "$0")/../.."
IMG=localhost:5001/mts-ml:0.4.1
case "${1:-}" in
  build)
    docker build -f backend/Dockerfile.ml -t $IMG backend && docker push $IMG ;;
  export|bench)
    script=ml/quantize/bge_m3.py; [ "$1" = bench ] && script=ml/quantize/bench.py
    docker run --rm -v "$PWD":/work -w /work -e PYTHONPATH=/work/backend/src \
      -v mts-hf-cache:/home/app/.cache/huggingface $IMG python $script "${@:2}" ;;
  *) sed -n '2,5p' "$0"; exit 1 ;;
esac
