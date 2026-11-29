"""규칙 기반 추출기. 두 가지 역할:
1. 평가의 비교 기준선 (LLM이 이보다 나아야 쓸 이유가 있다)
2. 게이트웨이 장애 시 대체 (서비스는 멈추지 않는다, 설계 6-A-2)
"""
from __future__ import annotations

import re

from ...data_factory.ground_truth import SYMBOLS

_NAMES = sorted(((w, s[0]) for s in SYMBOLS for w in [s[1], *s[2]]), key=lambda x: -len(x[0]))
_BUY = re.compile(r"사려|매수|샀|사다")
_SELL = re.compile(r"팔려|매도|팔았|팔다")


def _hour24(h: int) -> int:
    return h + 12 if 1 <= h <= 3 else h  # 장 시간(09~15:30) 기준으로 오후 보정


def extract(text: str) -> dict:
    out: dict = {"symbol": None, "side": None, "qty": None, "price": None,
                 "time_from": None, "time_to": None}
    low = text.lower()
    for w, code in _NAMES:
        if w.lower() in low:
            out["symbol"] = code
            break
    if _BUY.search(text) and not _SELL.search(text):
        out["side"] = "buy"
    elif _SELL.search(text) and not _BUY.search(text):
        out["side"] = "sell"
    if m := re.search(r"(\d[\d,]*)\s*주(?!소)", text):
        out["qty"] = int(m.group(1).replace(",", ""))
    if m := re.search(r"(\d[\d,]*)\s*원에", text):
        out["price"] = int(m.group(1).replace(",", ""))
    if m := re.search(r"(\d{1,2})시(?:\s*(\d{1,2})분)?(\s*쯤|\s*경)?", text):
        h, mm = _hour24(int(m.group(1))), int(m.group(2) or 0)
        t = h * 60 + mm
        lo, hi = (t - 10, t + 10) if (m.group(3) or m.group(2) is None) else (t, t)
        out["time_from"], out["time_to"] = (f"{lo // 60:02d}:{lo % 60:02d}",
                                            f"{hi // 60:02d}:{hi % 60:02d}")
    elif re.search(r"장\s*(열리|시작|개장)", text):
        out["time_from"], out["time_to"] = "09:00", "09:10"
    out["confidence"] = 0.5
    return out
