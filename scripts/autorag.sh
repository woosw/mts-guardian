#!/usr/bin/env bash
# AutoRAG 검색 구성 실험: 조항·평가 세트 내보내기 → autorag evaluate → 최적 구성 추출.
# 결과: data/autorag/<chunking>/project/<trial>/summary.csv, best.yaml
# 사용: scripts/autorag.sh [clause|fixed-400]   (첫 실행은 bge-m3·reranker 모델 내려받기로 오래 걸림)
set -euo pipefail
cd "$(dirname "$0")/.."
CH=${1:-clause}
IMG=localhost:5001/mts-autorag:0.3.27
W=data/autorag/$CH
mkdir -p $W/project
run() { docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e HF_HOME=/hf -v mts-hf-cache:/hf \
  -v "$PWD":/work -w /work -e AUTORAG_PROJECT=/work/$W/project $IMG "$@"; }
run python ml/autorag/export.py $W --chunking $CH
# 같은 폴더에서 다시 돌리면 새 trial 번호가 생긴다
run bash -c "cd $W/project && autorag evaluate --config /work/ml/autorag/config.yaml \
  --qa_data_path ../qa.parquet --corpus_data_path ../corpus.parquet --project_dir ."
T=$(ls -d $W/project/[0-9]* | sort -V | tail -1)
run python -c "from autorag.deploy import extract_best_config as e; import yaml; \
print(yaml.safe_dump(e('$T', '$T/best.yaml'), allow_unicode=True))"
echo "== $T/summary.csv"; cat $T/summary.csv
