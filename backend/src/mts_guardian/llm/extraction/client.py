"""문장 청구서 추출: 가드레일 → 게이트웨이(LiteLLM, OpenAI 호환) → 스키마·원문 근거 검증 → 대체.

환경변수
- LLM_GATEWAY_URL : 예) http://litellm.llm.svc.cluster.local:4000  (없으면 규칙 기반만 사용)
- LLM_API_KEY     : 서비스별 가상 키 (실제 상용 API 키는 게이트웨이 Secret에만)
- PROMPTS_DIR     : 프롬프트 폴더 (기본: 저장소 루트의 prompts/)
코드는 모델 별칭(`extract-vision`)만 안다. 외부 라이브러리 없이 표준 라이브러리로 호출한다.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from ...data_factory.ground_truth import SYMBOLS
from ..guardrails import injection_score, mask_pii
from . import baseline
from .schema import JSON_SCHEMA, validate

PROMPT_VERSION = "v1"
MODEL_ALIAS = "extract-vision"
BUSY_RETRIES = int(os.environ.get("LLM_BUSY_RETRIES", "2"))
BUSY_WAIT = float(os.environ.get("LLM_BUSY_WAIT", "10"))


@dataclass
class Extraction:
    fields: dict
    source: str  # llm / baseline / baseline_fallback
    prompt_version: str
    needs_review: bool
    problems: list[str] = field(default_factory=list)
    masked_text: str = ""
    pii_found: list[str] = field(default_factory=list)
    injection_score: float = 0.0


def _prompt(version: str = PROMPT_VERSION) -> str:
    root = Path(os.environ.get("PROMPTS_DIR") or Path(__file__).resolve().parents[5] / "prompts")
    raw = (root / "extract" / f"{version}.md").read_text(encoding="utf-8")
    body = re.sub(r"^---.*?---\s*", "", raw, flags=re.S)  # 머리말 제거
    table = "\n".join(f"- {c}: {n} ({', '.join(a)})" for c, n, a, _ in SYMBOLS)
    return body.replace("{symbol_table}", table)


def _call_gateway(system: str, user: str, timeout: float | None = None) -> dict:
    timeout = timeout or float(os.environ.get("LLM_TIMEOUT", "20"))
    url = os.environ["LLM_GATEWAY_URL"].rstrip("/") + "/v1/chat/completions"
    payload = {
        "model": MODEL_ALIAS,
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "claim", "schema": JSON_SCHEMA, "strict": True}},
        "metadata": {"prompt_version": PROMPT_VERSION, "task": "extract"},  # Langfuse로 전달
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get('LLM_API_KEY', '')}"})
    for attempt in range(BUSY_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = json.load(r)
            break
        except urllib.error.HTTPError as e:  # 무료 등급: 429(한도)·503(혼잡)은 기다렸다 다시
            if e.code not in (429, 503) or attempt == BUSY_RETRIES:
                raise
            time.sleep(BUSY_WAIT * (attempt + 1))
    return json.loads(body["choices"][0]["message"]["content"])


def extract(text: str, use_llm: bool | None = None) -> Extraction:
    masked, pii = mask_pii(text)
    inj = injection_score(masked)
    if use_llm is None:
        use_llm = bool(os.environ.get("LLM_GATEWAY_URL"))
    problems: list[str] = []
    if use_llm:
        user = f"<customer_message>\n{masked}\n</customer_message>"
        for _ in range(2):  # 스키마 실패 시 1회 재시도
            try:
                fields, problems = validate(_call_gateway(_prompt(), user), masked)
            except (OSError, TimeoutError, KeyError, json.JSONDecodeError) as e:  # URLError ⊂ OSError
                problems = [f"gateway_error:{type(e).__name__}"]
                break
            if not any(p.startswith(("not_object", "extra_fields")) for p in problems):
                review = bool(problems) or fields["confidence"] < 0.6 or inj > 0
                return Extraction(fields, "llm", PROMPT_VERSION, review, problems, masked, pii, inj)
    fields, more = validate(baseline.extract(masked), masked)
    src = "baseline_fallback" if use_llm else "baseline"
    return Extraction(fields, src, PROMPT_VERSION, True, problems + more, masked, pii, inj)
