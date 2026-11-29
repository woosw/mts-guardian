"""추출 결과 스키마와 검증 (출력 가드레일).

- 구조: 필드·타입·허용 값
- **원문 근거 검사:** 수량·가격 숫자는 (가린 뒤의) 원문에 실제로 있어야 한다. 없으면 지어낸 값으로 보고 지운다.
- 종목은 알려진 종목 코드만.
"""
from __future__ import annotations

import re

from ...data_factory.ground_truth import SYMBOLS

FIELDS = ("symbol", "side", "qty", "price", "time_from", "time_to")
CODES = {s[0] for s in SYMBOLS}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

JSON_SCHEMA = {  # 게이트웨이 structured output 용
    "type": "object",
    "additionalProperties": False,
    "required": [*FIELDS, "confidence"],
    "properties": {
        "symbol": {"type": ["string", "null"], "description": "6자리 종목 코드"},
        "side": {"type": ["string", "null"], "enum": ["buy", "sell", None]},
        "qty": {"type": ["integer", "null"]},
        "price": {"type": ["integer", "null"]},
        "time_from": {"type": ["string", "null"], "description": "HH:MM (KST)"},
        "time_to": {"type": ["string", "null"], "description": "HH:MM (KST)"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}


_KOR = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9,
        "열": 10, "스무": 20, "서른": 30, "마흔": 40, "쉰": 50, "오십": 50, "백": 100, "천": 1000}


def _numbers_in(text: str) -> set[int]:
    """원문에 나온 숫자. 아라비아 숫자 + '열 주'처럼 단위 앞의 한글 수사."""
    nums = {int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", text)}
    nums |= {v for w, v in _KOR.items() if re.search(rf"(?<![가-힣]){w}\s*주", text)}
    return nums


def validate(pred: dict, source_text: str) -> tuple[dict, list[str]]:
    """(정리된 결과, 문제 목록). 문제가 있는 필드는 None으로 바꾼다(지어내기보다 비워 두기)."""
    if not isinstance(pred, dict):
        return {f: None for f in FIELDS} | {"confidence": 0.0}, ["not_object"]
    out, problems = {}, []
    nums = _numbers_in(source_text)
    for f in FIELDS:
        v = pred.get(f)
        ok = True
        if v is None:
            pass
        elif f == "symbol":
            ok = isinstance(v, str) and v in CODES
        elif f == "side":
            ok = v in ("buy", "sell")
        elif f in ("qty", "price"):
            ok = isinstance(v, int) and not isinstance(v, bool) and v > 0
            if ok and v not in nums:
                ok = False
                problems.append(f"{f}_not_in_text")
        elif f in ("time_from", "time_to"):
            ok = isinstance(v, str) and bool(_HHMM.match(v))
        if not ok:
            if not problems or not problems[-1].startswith(f):
                problems.append(f"bad_{f}")
            v = None
        out[f] = v
    if out["time_from"] and out["time_to"] and out["time_from"] > out["time_to"]:
        out["time_from"], out["time_to"] = out["time_to"], out["time_from"]
    c = pred.get("confidence")
    out["confidence"] = float(c) if isinstance(c, (int, float)) and 0 <= c <= 1 else 0.0
    extra = set(pred) - set(FIELDS) - {"confidence"}
    if extra:
        problems.append("extra_fields")
    return out, problems
