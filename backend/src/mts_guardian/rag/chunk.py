"""문서 → 조항(절) → 검색 조각.

- 조항 id: `{doc_id}#{key}` (예: compensation_policy#제8조, incident_INC-20260312-02#원인). 평가 정답의 단위.
- 자르기 방식(실험 대상)
  - clause      : 조항 하나 = 조각 하나 (설계 기본값)
  - fixed-N     : 문서 본문을 N글자 창(겹침 N/4)으로 자름. 조각이 겹치는 조항들을 기록해 평가에 쓴다.
- 모든 조각 앞에 문서 제목과 조항 제목을 붙인다 (조각만 봐도 어느 문서·날짜인지 알도록).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .reports import make_reports

CORPUS_DIR = Path(__file__).with_name("corpus")


@dataclass
class Clause:
    clause_id: str
    doc_id: str
    title: str  # 문서 제목
    heading: str  # 예: 제8조 (손해 금액 계산)
    body: str


@dataclass
class Chunk:
    chunk_id: str
    text: str  # 검색·임베딩에 쓰는 글 (제목 포함)
    clauses: list[str] = field(default_factory=list)  # 겹치는 조항 id
    doc_id: str = ""
    heading: str = ""
    body: str = ""


def _parse_md(path: Path) -> list[Clause]:
    raw = path.read_text(encoding="utf-8")
    meta = dict(re.findall(r"^(\w+): (.+)$", raw.split("---")[1], flags=re.M))
    body = raw.split("---", 2)[2]
    out = []
    for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", body, flags=re.M | re.S):
        heading, text = m.group(1).strip(), m.group(2).strip()
        key = heading.split(" ")[0]
        out.append(Clause(f"{meta['doc_id']}#{key}", meta["doc_id"], meta["title"], heading, text))
    return out


def load_clauses(seed: int = 2026) -> list[Clause]:
    out: list[Clause] = []
    for p in sorted(CORPUS_DIR.glob("*.md")):
        out += _parse_md(p)
    for r in make_reports(seed):
        out += [Clause(f"{r['doc_id']}#{k}", r["doc_id"], r["title"], h, b) for k, h, b in r["sections"]]
    return out


def make_chunks(clauses: list[Clause], mode: str = "clause") -> list[Chunk]:
    if mode == "clause":
        return [Chunk(c.clause_id, f"{c.title} | {c.heading}\n{c.body}", [c.clause_id], c.doc_id,
                      c.heading, c.body) for c in clauses]
    m = re.fullmatch(r"fixed-(\d+)", mode)
    if not m:
        raise ValueError(mode)
    size = int(m.group(1))
    step = max(1, size - size // 4)
    out: list[Chunk] = []
    by_doc: dict[str, list[Clause]] = {}
    for c in clauses:
        by_doc.setdefault(c.doc_id, []).append(c)
    for doc_id, cs in by_doc.items():
        text, spans = "", []
        for c in cs:
            s = len(text)
            text += f"{c.heading}\n{c.body}\n"
            spans.append((s, len(text), c.clause_id))
        for i, start in enumerate(range(0, max(1, len(text) - size // 4), step)):
            end = min(len(text), start + size)
            hit = [cid for s, e, cid in spans if s < end and e > start]
            piece = text[start:end]
            out.append(Chunk(f"{doc_id}~{i}", f"{cs[0].title}\n{piece}", hit, doc_id,
                             cs[0].title, piece))
    return out
