"""과거 장애 보고서 (가상). 데이터 공장의 장애 생성기로 지난 달들의 장애를 만들고 보고서 문서로 쓴다.

원인 조사 에이전트(9단계)도 같은 보고서를 '과거 장애 검색' 도구로 쓴다.
같은 seed면 언제나 같은 보고서가 나온다.
"""
from __future__ import annotations

import random
from datetime import date, datetime

from ..data_factory.ground_truth import FEATURES, make_incidents

# 지난 장애 날짜 (2026년, 영업일)
DATES = [date(2026, 1, 15), date(2026, 2, 10), date(2026, 3, 12), date(2026, 4, 21),
         date(2026, 5, 7), date(2026, 6, 18), date(2026, 7, 2), date(2026, 8, 26),
         date(2026, 9, 9), date(2026, 10, 14)]
FEATURE_KO = {"login": "로그인", "order": "주문", "quote": "시세"}
KIND_KO = {"outage": "전면 장애", "partial": "부분 장애", "slowdown": "점진적 지연 장애"}
CAUSE_KO = {"deploy": "배포", "telecom": "통신사 연동 구간", "external_api": "외부 연동(시세·주문 중계)",
            "unknown": "원인 미특정"}


def _hm(ts: str) -> str:
    t = datetime.fromisoformat(ts)
    return f"{t.hour}시 {t.minute:02d}분"


def _cause_text(rng: random.Random, inc) -> str:  # noqa: ANN001
    if inc.root_cause == "deploy":
        ver = f"v3.{rng.randint(8, 14)}.{rng.randint(0, 5)}"
        os_ = {"android": "안드로이드", "ios": "iOS"}.get(inc.scope_os)
        who = f"{os_} 앱" if os_ else "주문 서버"
        return (f"장애 시작 약 {rng.randint(3, 15)}분 전에 배포된 {who} {ver}에서 주문 요청의 연결을 "
                f"재사용하지 않는 결함이 있었다. 연결 수가 한도에 닿으면서 요청이 시간 초과로 실패했다. "
                f"직전 버전으로 되돌린 뒤 정상화되었다.")
    if inc.root_cause == "telecom":
        return (f"{inc.scope_telecom} 망과 회사 사이 연동 구간의 장비 설정 변경으로 패킷 손실이 생겼다. "
                f"{inc.scope_telecom} 손님에게만 영향이 있었고, 통신사가 설정을 원복해 복구되었다. "
                f"약관 제4조에 따라 연동 구간 문제는 회사 책임으로 보고 보상했다.")
    if inc.root_cause == "external_api":
        return ("외부 시세·주문 중계 기관의 응답 시간이 평소의 수 배로 늘어 주문 처리 대기열이 밀렸다. "
                "중계 기관이 처리 서버를 늘려 해소되었고, 회사는 연동 시간 초과 값과 재시도 횟수를 조정했다.")
    return ("지표와 로그에서 뚜렷한 단서를 찾지 못했다. 배포 기록과 외부 연동 지연은 확인되지 않았고, "
            "재발 시 수집할 지표를 추가하기로 했다.")


def make_reports(seed: int = 2026) -> list[dict]:
    """[{doc_id, title, sections: [(key, heading, body)], incident}]"""
    out = []
    for d in DATES:
        rng = random.Random(f"{seed}-{d}")
        incs = make_incidents(rng, d, 3)
        inc = incs[rng.randrange(len(incs))]
        feat = FEATURE_KO[inc.feature]
        title = f"{d.year}년 {d.month}월 {d.day}일 {feat} 장애 보고서 ({inc.incident_id})"
        scope = []
        if inc.scope_os != "all":
            scope.append({"android": "안드로이드", "ios": "iOS"}[inc.scope_os] + " 손님")
        if inc.scope_telecom != "all":
            scope.append(f"{inc.scope_telecom} 손님")
        scope_txt = ", ".join(scope) or "전체 손님"
        n_cust = rng.randint(40, 900)
        n_paid = int(n_cust * rng.uniform(0.3, 0.7))
        total = n_paid * rng.randint(3, 40) * 1000
        disputes = rng.randint(0, max(1, n_paid // 20))
        sections = [
            ("개요", "개요",
             f"{d.year}년 {d.month}월 {d.day}일 {_hm(inc.start)}부터 {_hm(inc.end)}까지 MTS {feat} 기능에 "
             f"{KIND_KO[inc.kind]}가 있었다. 에러 코드는 {inc.error_code}이며 화면에는 "
             f"\"{FEATURES[inc.feature][1]}\" 문구가 표시되었다."),
            ("원인", "원인", f"원인 분류: {CAUSE_KO[inc.root_cause]}. " + _cause_text(rng, inc)
             + (f" 부원인으로 {CAUSE_KO[inc.secondary_cause]} 문제도 겹쳤다." if inc.secondary_cause else "")),
            ("영향", "영향 범위",
             f"영향 범위는 {scope_txt}이다. 장애 구간 안에서 주문 시도가 실패한 손님은 {n_cust:,}명이었다."),
            ("보상", "조치와 보상",
             f"장애 종료 후 보상기준 v1로 판정해 {n_paid:,}명에게 앱으로 먼저 보상을 안내했고, 총 보상액은 "
             f"{total:,}원이었다. 나머지 손님은 복구 후 가격이 불리하지 않아 0원이었다. "
             f"이의 제기는 {disputes}건 접수되어 상담원이 기록을 재확인했다."),
        ]
        out.append({"doc_id": f"incident_{inc.incident_id}", "title": title, "sections": sections,
                    "incident": inc})
    return out
