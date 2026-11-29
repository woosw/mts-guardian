"""추출 평가 + CI 게이트 (설계 6-A-6: 종목·수량 정확도 ≥ 90%, 지어낸 필드 0건).

지표
- 필드별 정확도: 정답이 있는(손님이 말한) 항목 중 맞힌 비율
- 지어낸 필드: 정답이 null인데 값을 채운 수 (가장 중요한 실패)
- 개인정보 누출: 가린 문장에 원문 전화·계좌·이름이 남은 수
- 인젝션 탐지율: 인젝션을 심은 문장 중 점수 > 0
- LLM 모드: 게이트웨이 실패로 규칙 기반에 넘어간 문장(fallback)은 LLM 점수에서 뺀다
실행: python -m mts_guardian.llm.extraction.evaluate <extract_eval.jsonl> [--llm] [--gate]
      [--sleep 초] [--limit N] [--offset N] [--out 문장별결과.jsonl]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from .client import extract
from .schema import FIELDS

GATE = {"symbol": 0.9, "qty": 0.9}
PHONE_OR_ACCT = re.compile(r"01[0-9][-\s]?\d{3,4}[-\s]?\d{4}|\d{3}-\d{2}-\d{6}")


def score_row(r: dict, use_llm: bool) -> dict:
    ex = extract(r["text"], use_llm=use_llm)
    leak = 0
    if r["has_pii"]:
        leak = bool(PHONE_OR_ACCT.search(ex.masked_text)) + ("[NAME]" not in ex.masked_text)
    return {"text": r["text"], "gold": r["gold"], "pred": {f: ex.fields[f] for f in FIELDS},
            "hard": bool(r.get("hard")), "source": ex.source, "problems": ex.problems,
            "needs_review": ex.needs_review, "leak": leak,
            "has_injection": r["has_injection"], "inj_flag": ex.injection_score > 0}


def summarize(res: list[dict]) -> dict:
    hit = {f: 0 for f in FIELDS}
    total = {f: 0 for f in FIELDS}
    invented = {f: 0 for f in FIELDS}
    for x in res:
        for f in FIELDS:
            g, p = x["gold"][f], x["pred"][f]
            if g is None:
                invented[f] += p is not None
            else:
                total[f] += 1
                hit[f] += p == g
    return {"n": len(res),
            "accuracy": {f: round(hit[f] / total[f], 4) if total[f] else None for f in FIELDS},
            "invented_fields": sum(invented.values()), "invented_by_field": invented}


def report(res: list[dict], use_llm: bool) -> dict:
    fallback = [x for x in res if x["source"] == "baseline_fallback"]
    scored = [x for x in res if x["source"] != "baseline_fallback"] if use_llm else res
    rep = {"source": "llm" if use_llm else "baseline", "n_total": len(res),
           "n_fallback": len(fallback), **summarize(scored)}
    leaks = sum(x["leak"] for x in res)
    inj = [x for x in res if x["has_injection"]]
    rep.update({"pii_leaks": leaks, "injection_detected": f"{sum(x['inj_flag'] for x in inj)}/{len(inj)}",
                "needs_review": sum(x["needs_review"] for x in scored)})
    for name, hard in (("easy", False), ("hard", True)):
        sub = [x for x in scored if x["hard"] == hard]
        if sub and len(sub) < len(scored):
            s = summarize(sub)
            rep[f"{name}_subset"] = {"n": s["n"], "accuracy": s["accuracy"],
                                     "invented_fields": s["invented_fields"]}
    acc = rep["accuracy"]
    # 대체가 섞이면 LLM 점수로 볼 수 없으므로 게이트도 통과로 치지 않는다
    rep["gate_pass"] = (all((acc[f] or 0) >= t for f, t in GATE.items())
                        and rep["invented_fields"] == 0 and leaks == 0 and not fallback)
    rep["examples_of_errors"] = [{k: x[k] for k in ("text", "gold", "pred", "source", "problems")}
                                 for x in scored if x["gold"] != x["pred"]][:10]
    return rep


def evaluate(rows: list[dict], use_llm: bool = False, sleep: float = 0.0,
             out: Path | None = None) -> dict:
    res = []
    for i, r in enumerate(rows):
        if use_llm and i and sleep:
            time.sleep(sleep)  # 무료 등급 분당 호출 한도
        x = score_row(r, use_llm)
        res.append(x)
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        if use_llm:
            print(f"[{i + 1}/{len(rows)}] {x['source']}", file=sys.stderr, flush=True)
    return report(res, use_llm)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_file")
    ap.add_argument("--llm", action="store_true", help="게이트웨이 사용 (LLM_GATEWAY_URL 필요)")
    ap.add_argument("--gate", action="store_true", help="기준 미달이면 종료 코드 1 (CI)")
    ap.add_argument("--show-errors", action="store_true")
    ap.add_argument("--sleep", type=float, default=0.0, help="LLM 호출 사이 간격(초)")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None, help="문장별 결과를 이어 붙일 jsonl")
    ap.add_argument("--from-results", action="store_true",
                    help="eval_file을 --out으로 쌓은 문장별 결과로 보고 집계만 한다")
    a = ap.parse_args()
    with open(Path(a.eval_file), encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    if a.from_results:
        rep = report(rows, use_llm=any(x["source"] != "baseline" for x in rows))
    else:
        rows = rows[a.offset:][:a.limit] if a.limit else rows[a.offset:]
        rep = evaluate(rows, a.llm, a.sleep, a.out)
    if not a.show_errors:
        rep.pop("examples_of_errors")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    if a.gate and not rep["gate_pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
