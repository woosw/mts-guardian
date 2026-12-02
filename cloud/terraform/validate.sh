#!/usr/bin/env bash
# 계정 없이 문법·스키마 검사 (호스트 설치 없이 컨테이너). 사용: bash cloud/terraform/validate.sh
set -euo pipefail
cd "$(dirname "$0")"
TF="docker run --rm -v $PWD:/tf -v mts-tf-plugins:/root/.terraform.d/plugin-cache -e TF_PLUGIN_CACHE_DIR=/root/.terraform.d/plugin-cache hashicorp/terraform:1.10.5"
$TF -chdir=/tf fmt -check -recursive -diff
for d in bootstrap main; do
  $TF -chdir=/tf/$d init -backend=false -input=false >/dev/null
  $TF -chdir=/tf/$d validate
done
