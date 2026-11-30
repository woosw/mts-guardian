"""RAG 평가 세트 (문서보다 먼저 정한 질문 → 정답 조항).

- gold: 답의 근거가 되는 조항 id 목록 (하나라도 top-k 안에 있으면 검색 적중)
- gold 가 빈 목록이면 '문서에 없음'이 정답인 질문
- split: test 는 구성 선택에 쓰지 않는다 (질문 문자열 해시로 고정)
상담원이 "도움 안 됨"을 누른 질문은 여기에 추가한다 (설계 2절 피드백 루프).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .reports import CAUSE_KO, FEATURE_KO, make_reports

CP, TM, CM = "compensation_policy", "terms", "counselor_manual"

STATIC: list[tuple[str, list[str]]] = [
    # 보상기준
    ("장애 때 주문이 실패했는데 어떤 경우에 보상 대상인가요?", [f"{CP}#제2조"]),
    ("잔고가 부족해서 거절된 주문도 장애 보상을 받을 수 있나요?", [f"{CP}#제2조"]),
    ("같은 종목을 장애 중에 다섯 번 눌렀으면 다섯 번 다 보상되나요?", [f"{CP}#제3조"]),
    ("매수랑 매도를 둘 다 눌러놨는데 어떻게 계산하나요?", [f"{CP}#제4조"]),
    ("매수 가능 금액보다 많은 수량을 주문했으면 보상 수량은?", [f"{CP}#제5조"]),
    ("보유 수량 정보가 확인 안 되면 보상은 어떻게 되나요?", [f"{CP}#제5조"]),
    ("지정가 매수 주문은 어떤 경우에 체결된 걸로 보나요?", [f"{CP}#제6조"]),
    ("시장가 주문의 체결 가격은 어떻게 정하나요?", [f"{CP}#제6조"]),
    ("보상 계산에서 기준가격은 언제 가격인가요?", [f"{CP}#제7조"]),
    ("매도 실패했는데 복구 후 가격이 올랐으면 보상이 얼마인가요?", [f"{CP}#제8조", f"{CM}#제8조"]),
    ("매수에 실패했을 때 손해 금액 계산식이 뭔가요?", [f"{CP}#제8조"]),
    ("손님이 장애 덕분에 이득을 봤으면 회사가 돌려받나요?", [f"{CP}#제8조"]),
    ("장애 한 건당 보상 최대 금액이 얼마인가요?", [f"{CP}#제9조"]),
    ("손님이 전화 주문을 시도하지 않았는데 보상 대상인가요?", [f"{CP}#제10조"]),
    ("장애 중에 영업점에서 같은 주문이 체결됐으면 보상하나요?", [f"{CP}#제10조"]),
    ("보상금은 언제 입금되나요?", [f"{CP}#제11조"]),
    ("손님이 따로 청구서를 내야 보상을 받나요?", [f"{CP}#제11조"]),
    ("보상 금액에 이의가 있으면 며칠 안에 제기해야 하나요?", [f"{CP}#제12조", f"{CM}#제6조"]),
    ("재판정할 때 손님 기억대로 수량을 바꿔 주나요?", [f"{CP}#제12조"]),
    ("앱 기록이 없는 손님은 어떻게 보상을 신청하나요?", [f"{CP}#제13조", f"{CM}#제5조"]),
    ("규칙이 바뀌면 예전 판정도 다시 계산하나요?", [f"{CP}#제14조"]),
    ("보상 금액은 누가 정하나요?", [f"{CP}#제1조"]),
    # 약관
    ("약관에서 주문 장애는 어떻게 정의하나요?", [f"{TM}#제2조"]),
    ("시세가 안 바뀌는 것도 장애에 들어가나요?", [f"{TM}#제2조"]),
    ("외부 연동 시스템 문제로 생긴 장애도 회사 책임인가요?", [f"{TM}#제3조"]),
    ("손님 휴대폰이 고장 나서 주문 못 한 건 보상되나요?", [f"{TM}#제4조"]),
    ("KT 손님만 접속이 안 됐는데 회사 책임인가요?", [f"{TM}#제4조"]),
    ("MTS가 안 될 때 쓸 수 있는 대체 주문 수단이 뭐가 있나요?", [f"{TM}#제5조", f"{CM}#제10조"]),
    ("장애가 나면 회사는 어디에 공지하나요?", [f"{TM}#제6조"]),
    ("구버전 앱을 쓰던 손님은 보상에서 빠지나요?", [f"{TM}#제7조"]),
    ("회사 처리 결과에도 동의 못 하면 어디에 조정을 신청하나요?", [f"{TM}#제8조"]),
    ("주문 기록은 몇 년 동안 보관하나요?", [f"{TM}#제9조"]),
    ("약관을 바꿀 때 언제 공지하나요?", [f"{TM}#제10조"]),
    # 상담 매뉴얼
    ("장애 문의 응대 순서를 알려 주세요", [f"{CM}#제1조"]),
    ("본인 확인할 때 계좌번호를 물어봐도 되나요?", [f"{CM}#제2조"]),
    ("손님이 지금 주식을 사도 되냐고 물으면 어떻게 답하나요?", [f"{CM}#제3조"]),
    ("손님이 더 큰 금액을 달라고 하면 약속해도 되나요?", [f"{CM}#제4조"]),
    ("손님이 주문 시각을 정확히 기억 못 하면 어떻게 받나요?", [f"{CM}#제5조"]),
    ("이의 제기 처리 예정일은 며칠 이내로 안내하나요?", [f"{CM}#제6조"]),
    ("손님이 말한 수량이 기록과 다를 때 어떻게 설명하나요?", [f"{CM}#제7조"]),
    ("보상이 0원으로 나온 손님에게 어떻게 설명하나요?", [f"{CM}#제8조", f"{CP}#제8조"]),
    ("손님이 금감원에 민원 넣겠다고 하면 어떻게 하나요?", [f"{CM}#제9조"]),
    ("장애가 아직 진행 중일 때 보상 금액을 물으면?", [f"{CM}#제10조"]),
    ("이미 보상을 수락했는데 같은 주문으로 또 청구하면?", [f"{CM}#제11조"]),
    ("상담 메모에 손님 전화번호를 적어도 되나요?", [f"{CM}#제12조"]),
]

NO_ANSWER: list[str] = [
    "해외주식 환전 수수료는 얼마인가요?",
    "신용융자 이자율이 몇 퍼센트인가요?",
    "공모주 청약은 몇 시까지 가능한가요?",
    "ISA 계좌 비과세 한도가 얼마인가요?",
    "펀드 환매 대금은 며칠 뒤에 들어오나요?",
    "연금저축 세액공제 한도를 알려 주세요",
    "상담원 점심시간은 언제인가요?",
    "파생상품 증거금률은 얼마인가요?",
    "외화 RP 금리가 얼마인가요?",
    "미성년자 계좌 개설에 필요한 서류는?",
    "로보어드바이저 수수료는 얼마인가요?",
    "배당금은 언제 지급되나요?",
]


def _report_questions(seed: int = 2026) -> list[tuple[str, list[str]]]:
    out = []
    for r in make_reports(seed):
        inc, did = r["incident"], r["doc_id"]
        y, m, d = int(inc.incident_id[4:8]), int(inc.incident_id[8:10]), int(inc.incident_id[10:12])
        feat = FEATURE_KO[inc.feature]
        out += [
            (f"{m}월 {d}일 {feat} 장애 원인이 뭐였나요?", [f"{did}#원인"]),
            (f"{y}년 {m}월 {d}일 장애 때 보상은 몇 명에게 얼마나 했나요?", [f"{did}#보상"]),
            (f"{m}월 {d}일 장애는 몇 시부터 몇 시까지였나요?", [f"{did}#개요"]),
        ]
        if inc.scope_telecom != "all":
            out.append((f"{inc.scope_telecom} 손님만 피해 본 과거 장애가 있었나요?", [f"{did}#영향", f"{did}#원인"]))
        if inc.root_cause == "deploy":
            out.append((f"{m}월에 배포 때문에 난 장애는 어떻게 복구했나요?", [f"{did}#원인"]))
    # 원인 분류별 (여러 보고서가 정답일 수 있음)
    by = {}
    for r in make_reports(seed):
        by.setdefault(r["incident"].root_cause, []).append(f"{r['doc_id']}#원인")
    for cause, ids in by.items():
        if cause != "unknown":
            out.append((f"지난 장애 중 원인이 {CAUSE_KO[cause]}였던 사례를 알려 주세요", ids))
    return out


def split_of(q: str) -> str:
    return "test" if int(hashlib.sha1(q.encode()).hexdigest(), 16) % 3 == 0 else "dev"


def build(seed: int = 2026) -> list[dict]:
    rows = [{"question": q, "gold": g} for q, g in STATIC + _report_questions(seed)]
    rows += [{"question": q, "gold": []} for q in NO_ANSWER]
    seen, out = set(), []
    for r in rows:
        if r["question"] in seen:  # 같은 질문이 두 번 생기면 정답을 합친다
            next(x for x in out if x["question"] == r["question"])["gold"] += r["gold"]
            continue
        seen.add(r["question"])
        out.append(r | {"split": split_of(r["question"])})
    return out


if __name__ == "__main__":
    import sys
    rows = build()
    p = Path(sys.argv[1] if len(sys.argv) > 1 else "rag_eval.jsonl")
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"{len(rows)} questions → {p}")
