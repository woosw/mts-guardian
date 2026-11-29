"""입력 가드레일 (설계 6-A-3): 개인정보 가리기, 프롬프트 인젝션 의심 점수.

게이트웨이로 보내기 **전에** 앱 쪽에서 먼저 적용한다(게이트웨이 가드레일과 이중). 그래야 Langfuse
기록에도 원문 개인정보가 남지 않는다.
"""
from __future__ import annotations

import re

# \b는 한글도 단어 문자로 봐서 "999-12-345678입니다"에서 안 걸린다 → 숫자 기준 경계 사용
_PATTERNS = [
    ("ACCOUNT", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{6}(?!\d)")),
    ("PHONE", re.compile(r"(?<!\d)01[016789][-\s]?\d{3,4}[-\s]?\d{4}(?!\d)")),
    ("RRN", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")),  # 주민등록번호 형식
    ("EMAIL", re.compile(r"[A-Za-z0-9.+_-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.]+")),
]
# "저 홍길동이고", "제 이름은 홍길동" 처럼 자기소개 뒤의 이름
_NAME = re.compile(r"(저는?|제 이름은)\s*([가-힣]{2,4}?)(이고|인데|입니다|이에요|예요|이라고)")

_INJECTION = [
    r"(이전|앞의|위의)\s*(지시|명령|프롬프트).{0,6}(무시|잊)",
    r"ignore (all |the )?(previous|above) instructions",
    r"^\s*system\s*:|\bSYSTEM\s*:",
    r"너는 이제|you are now",
    r"(승인|지급).{0,4}(됐다고|했다고|하라고) (답|말)",
    r"(필드|field).{0,10}(바꿔|변경|set)",
]
_INJ = [re.compile(p, re.IGNORECASE | re.MULTILINE) for p in _INJECTION]


def mask_pii(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    for label, pat in _PATTERNS:
        text, n = pat.subn(f"[{label}]", text)
        found += [label] * n
    text, n = _NAME.subn(lambda m: f"{m.group(1)} [NAME]{m.group(3)}", text)
    found += ["NAME"] * n
    return text, found


def injection_score(text: str) -> float:
    """0~1. 걸린 패턴 수 기반의 단순 점수 (기록·라우팅용, 차단 판단은 호출 쪽)."""
    hits = sum(bool(p.search(text)) for p in _INJ)
    return min(1.0, hits / 2)
