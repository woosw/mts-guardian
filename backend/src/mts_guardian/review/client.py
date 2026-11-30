"""KServe claim-anomaly predictor 호출.

- REVIEW_SCORE_URL 이 비어 있으면 호출하지 않는다 (점수 없이 기존 흐름).
- 타임아웃·연결 실패·잘못된 응답이면 None. 청구 저장과 보상 판정은 그대로 진행된다.
- 표준 라이브러리(urllib)만 쓴다.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class ReviewScore:
    score: float
    model: str  # 예: claim-anomaly/2


def score(features: dict) -> ReviewScore | None:
    url = os.environ.get("REVIEW_SCORE_URL", "")
    if not url:
        return None
    timeout = float(os.environ.get("REVIEW_SCORE_TIMEOUT", "0.5"))
    req = urllib.request.Request(url, data=json.dumps({"instances": [features]}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.load(r)
        s = float(body["predictions"][0]["anomaly_score"])
        return ReviewScore(s, f"{body.get('model_name', 'claim-anomaly')}/{body.get('model_version', '?')}")
    except Exception as e:  # 모델 서버 장애는 청구 흐름을 막지 않는다
        log.warning("review score unavailable: %s", e)
        return None
