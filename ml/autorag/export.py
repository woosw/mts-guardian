"""우리 조항·평가 세트 → AutoRAG 입력 형식 (corpus.parquet, qa.parquet).

- corpus: doc_id = 조항 id, contents = 검색 조각 글 (제목 포함), metadata.last_modified_datetime 필수
- qa: dev 분할의 '답이 있는' 질문만. retrieval_gt 는 [[정답1], [정답2]] (바깥 = 또는)
  test 분할은 AutoRAG 실험에도 쓰지 않는다 (구성 선택에 쓰지 않은 데이터로 최종 확인)
사용: python ml/autorag/export.py OUT_DIR [--chunking clause|fixed-N]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "src"))
from mts_guardian.rag.chunk import load_clauses, make_chunks  # noqa: E402
from mts_guardian.rag.evalset import build  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--chunking", default="clause")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    chunks = make_chunks(load_clauses(), a.chunking)
    ts = datetime(2026, 11, 30)
    corpus = pd.DataFrame([{"doc_id": c.chunk_id, "contents": c.text, "path": c.doc_id,
                            "metadata": {"last_modified_datetime": ts, "clauses": c.clauses}}
                           for c in chunks]).reset_index(drop=True)
    # 고정 길이 자르기면 정답 조항과 겹치는 조각 아무거나 맞으면 적중
    by_clause: dict[str, list[str]] = {}
    for c in chunks:
        for cid in c.clauses:
            by_clause.setdefault(cid, []).append(c.chunk_id)
    rows = [r for r in build() if r["split"] == "dev" and r["gold"]]
    qa = pd.DataFrame([{"qid": f"q{i:03d}", "query": r["question"],
                        "retrieval_gt": [[x] for g in r["gold"] for x in by_clause[g]],
                        "generation_gt": [r["gold"][0]]} for i, r in enumerate(rows)]).reset_index(drop=True)
    corpus.to_parquet(out / "corpus.parquet", index=False)
    qa.to_parquet(out / "qa.parquet", index=False)
    print(f"corpus {len(corpus)} / qa {len(qa)} → {out}")


if __name__ == "__main__":
    main()
