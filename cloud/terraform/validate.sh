#!/usr/bin/env bash
# 계정 없이 검사 (호스트 설치 없이 컨테이너): fmt → 모든 모듈·컴포넌트 validate → 모듈 테스트 → Lambda 문법
# 사용: bash cloud/terraform/validate.sh
set -euo pipefail
cd "$(dirname "$0")/.."   # cloud/ 를 마운트 (컴포넌트가 ../lambda 코드를 읽음)
TF="docker run --rm -v $PWD:/c -v mts-tf-plugins:/root/.terraform.d/plugin-cache -e TF_PLUGIN_CACHE_DIR=/root/.terraform.d/plugin-cache -e TF_DATA_DIR=.terraform-validate hashicorp/terraform:1.10.5"

$TF -chdir=/c/terraform fmt -check -recursive -diff

dirs=$(cd terraform && find bootstrap modules envs -name '*.tf' -not -path '*/.terraform*/*'-not -path '*/tests/*' -printf '%h\n' | sort -u)
for d in $dirs; do
  echo "== validate $d"
  $TF -chdir=/c/terraform/$d init -backend=false -input=false >/dev/null
  $TF -chdir=/c/terraform/$d validate -no-color | tail -1
done

for d in $(cd terraform && find modules -name '*.tftest.hcl' -printf '%h\n' | xargs -n1 dirname | sort -u); do
  echo "== test $d"
  $TF -chdir=/c/terraform/$d init -backend=false -input=false -upgrade >/dev/null
  $TF -chdir=/c/terraform/$d test -no-color
done

docker run --rm -v $PWD/lambda:/l python:3.12-slim python -m py_compile /l/cost_guard/handler.py /l/promotion_hook/handler.py /l/claims_ingest/handler.py
echo "lambda py_compile OK"
