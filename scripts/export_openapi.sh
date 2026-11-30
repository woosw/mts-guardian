#!/usr/bin/env bash
# API 명세 내보내기: 코드(FastAPI) → docs/api/openapi.json → frontend/lib/api-types.ts
# 명세 파일이 백엔드·프론트엔드 공통 기준이다. 테스트(test_spec_file_matches_code)가 어긋남을 잡는다.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p docs/api
docker run --rm -v "$PWD":/work -w /work/backend -e PYTHONPATH=src \
  -v mts-pip-cache:/root/.cache/pip python:3.12-slim bash -c "
  pip install -q --root-user-action=ignore fastapi==0.115.6 SQLAlchemy==2.0.36 &&
  python -c '
import json
from mts_guardian.api.main import create_app
from mts_guardian.db.session import Database
from mts_guardian.events import MemoryBus
spec = create_app(Database(\"sqlite://\"), MemoryBus()).openapi()
open(\"../docs/api/openapi.json\", \"w\", encoding=\"utf-8\").write(json.dumps(spec, ensure_ascii=False, indent=2) + \"\n\")
print(\"paths:\", len(spec[\"paths\"]))
'"
if [ -f frontend/package.json ]; then
  bash scripts/fe.sh npm run gen:api
fi
