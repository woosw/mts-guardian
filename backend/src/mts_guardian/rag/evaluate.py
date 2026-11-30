"""RAG 평가 (설계 7-6 병합 기준: top-5 적중 ≥ 85%, 인용 정확도 ≥ 90%, '문서에 없음' 정확도 ≥ 90%).

지표
- hit@k, mrr        : 답이 있는 질문에서 정답 조항이 상위 k 안에 있는 비율 / 역순위 평균
- noans_acc         : 답이 없는 질문에 '근거 없음'으로 답한 비율
- false_noans       : 답이 있는 질문인데 '근거 없음'으로 답한 비율 (낮을수록 좋음)
- cite_acc          : 답한 질문 중 인용 조항이 정답 조항에 드는 비율 (발췌 답변이면 1순위 조항)
임계값(threshold)은 dev 에서 noans_acc 와 1-false_noans 의 평균이 가장 큰 값으로 고르고 test 에 그대로 쓴다.
사용: python -m mts_guardian.rag.evaluate [--embedder hash] [--method hybrid] [--alpha 0.5] [--chunking clause]
      [--llm] [--gate]
"""
from __future__ import annotations

import argparse
import json
import sys

import numpy as np

from .answer import ask
from .chunk import load_clauses, make_chunks
from .evalset import build
from .retrieve import Config, Retriever, confidence, tokenize

GATE = {"hit@5": 0.85, "cite_acc": 0.90, "noans_acc": 0.90}


def retrieval_rows(r: Retriever, rows: list[dict], k: int = 5) -> list[dict]:
    out = []
    for q in rows:
        hits = r.search(q["question"], k=max(k, r.cfg.top_k))
        ranked = list(dict.fromkeys(cid for h in hits for cid in h.chunk.clauses))
        rank = next((i + 1 for i, c in enumerate(ranked) if c in q["gold"]), None)
        out.append(q | {"conf": confidence(hits, r.cfg, len(tokenize(q["question"]))),
                        "rank": rank, "top_ids": ranked[:k], "top1": hits[0].chunk.clauses[:1]})
    return out


def tune_threshold(rows: list[dict]) -> float:
    confs = sorted({round(r["conf"], 4) for r in rows})
    cands = [0.0] + [(a + b) / 2 for a, b in zip(confs, confs[1:])]

    def bal(t):  # noqa: ANN001
        na = [r for r in rows if not r["gold"]]
        ans = [r for r in rows if r["gold"]]
        return (np.mean([r["conf"] < t for r in na]) if na else 1) * 0.5 + \
            (np.mean([r["conf"] >= t for r in ans]) if ans else 1) * 0.5
    return float(max(cands, key=lambda t: (bal(t), -t)))


def metrics(rows: list[dict], thr: float, k: int = 5) -> dict:
    ans = [r for r in rows if r["gold"]]
    na = [r for r in rows if not r["gold"]]
    answered = [r for r in ans if r["conf"] >= thr]
    return {
        "n": len(rows), f"hit@{k}": float(np.mean([r["rank"] is not None and r["rank"] <= k for r in ans])),
        "hit@1": float(np.mean([r["rank"] == 1 for r in ans])),
        "mrr": float(np.mean([1 / r["rank"] if r["rank"] else 0 for r in ans])),
        "noans_acc": float(np.mean([r["conf"] < thr for r in na])) if na else 1.0,
        "false_noans": float(np.mean([r["conf"] < thr for r in ans])),
        "cite_acc": float(np.mean([bool(set(r["top1"]) & set(r["gold"])) for r in answered])) if answered else 0.0,
        "threshold": round(thr, 4),
    }


def run(cfg: Config, chunking: str = "clause", rows: list[dict] | None = None) -> dict:
    rows = rows or build()
    r = Retriever(make_chunks(load_clauses(), chunking), cfg)
    rr = retrieval_rows(r, rows)
    dev = [x for x in rr if x["split"] == "dev"]
    test = [x for x in rr if x["split"] == "test"]
    thr = tune_threshold(dev)
    return {"config": cfg.label(), "chunking": chunking, "dev": metrics(dev, thr),
            "test": metrics(test, thr), "misses": [
                {"q": x["question"], "gold": x["gold"], "top": x["top_ids"][:3], "conf": round(x["conf"], 3)}
                for x in test if (x["gold"] and (x["rank"] is None or x["rank"] > 5))
                or (not x["gold"] and x["conf"] >= thr)], "retriever": r}


def llm_eval(r: Retriever, rows: list[dict], thr: float) -> dict:
    """LLM 답변까지: 인용 정확도(인용 ⊂ 정답 조항), 인용 검사 실패율, 근거 없음 정확도."""
    res = []
    for q in rows:
        a = ask(q["question"], r, thr, use_llm=True)
        cited = {c.id for c in a.citations}
        res.append({"gold": q["gold"], "status": a.status, "source": a.source,
                    "cite_ok": bool(cited) and cited <= set(q["gold"]), "problems": a.problems})
    ans = [x for x in res if x["gold"] and x["status"] == "answered"]
    na = [x for x in res if not x["gold"]]
    return {"llm_cite_acc": float(np.mean([x["cite_ok"] for x in ans])) if ans else 0.0,
            "llm_noans_acc": float(np.mean([x["status"] != "answered" for x in na])) if na else 1.0,
            "llm_share": float(np.mean([x["source"] == "llm" for x in res])),
            "check_fail": float(np.mean([any(p.startswith(("cite_", "quote_", "no_cit")) for p in x["problems"])
                                         for x in res]))}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", default="hash")
    ap.add_argument("--method", default="hybrid")
    ap.add_argument("--alpha", type=float, default=0.5)
    ap.add_argument("--reranker", default=None)
    ap.add_argument("--chunking", default="clause")
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--gate", action="store_true")
    a = ap.parse_args()
    cfg = Config(method=a.method, alpha=a.alpha, embedder=a.embedder, reranker=a.reranker)
    out = run(cfg, a.chunking)
    r = out.pop("retriever")
    if a.llm:
        test = [x for x in build() if x["split"] == "test"]
        out["test"] |= llm_eval(r, test, out["test"]["threshold"])
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.gate:
        t = out["test"]
        bad = [f"{k} {t.get('llm_' + k, t[k]):.2f} < {v}" for k, v in GATE.items() if t.get("llm_" + k, t[k]) < v]
        if bad:
            print("GATE FAIL:", "; ".join(bad), file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
