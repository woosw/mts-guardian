#!/usr/bin/env bash
# 계정 없이 문법·스키마 검사 (호스트 설치 없이 컨테이너). 사용: bash cloud/terraform/validate.sh
set -euo pipefail
cd "$(dirname "$0")/.."   # cloud/ 를 마운트 (main 이 ../../lambda 코드를 읽음)
TF="docker run --rm -v $PWD:/c -v mts-tf-plugins:/root/.terraform.d/plugin-cache -e TF_PLUGIN_CACHE_DIR=/root/.terraform.d/plugin-cache hashicorp/terraform:1.10.5"
$TF -chdir=/c/terraform fmt -check -recursive -diff
for d in bootstrap main workspace; do
  echo "== $d"
  $TF -chdir=/c/terraform/$d init -backend=false -input=false >/dev/null
  $TF -chdir=/c/terraform/$d validate
done
# Lambda 코드 문법
docker run --rm -v $PWD/lambda:/l python:3.12-slim python -m py_compile /l/cost_guard/handler.py /l/promotion_hook/handler.py /l/claims_ingest/handler.py
echo "lambda py_compile OK"
