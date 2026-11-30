"""RAG: 조항 자르기, 검색, 근거 없음, 투자 조언 거절, 인용 검사, API. (외부 모델 없이 hash 임베딩)"""
from fastapi.testclient import TestClient

from mts_guardian.api.main import create_app
from mts_guardian.db.models import Base
from mts_guardian.db.session import Database
from mts_guardian.events import MemoryBus
from mts_guardian.rag.answer import NOT_FOUND, ask, check_citations
from mts_guardian.rag.chunk import load_clauses, make_chunks
from mts_guardian.rag.evalset import build
from mts_guardian.rag.evaluate import run
from mts_guardian.rag.retrieve import Config, Retriever


def test_clauses_and_reports():
    cs = load_clauses()
    ids = {c.clause_id for c in cs}
    assert {"compensation_policy#제8조", "terms#제5조", "counselor_manual#제3조"} <= ids
    assert sum(c.doc_id.startswith("incident_") for c in cs) == 40  # 보고서 10건 × 4절
    assert load_clauses() == cs  # 결정적


def test_evalset_gold_exists():
    ids = {c.clause_id for c in load_clauses()}
    rows = build()
    assert all(set(r["gold"]) <= ids for r in rows)
    assert sum(not r["gold"] for r in rows) >= 10 and {r["split"] for r in rows} == {"dev", "test"}


def test_fixed_chunks_track_clauses():
    ch = make_chunks(load_clauses(), "fixed-300")
    assert all(c.clauses for c in ch) and max(len(c.body) for c in ch) <= 300


def test_retrieval_finds_clause():
    r = Retriever(make_chunks(load_clauses()), Config(method="hybrid"))
    top = [cid for h in r.search("전화 주문을 시도하지 않았는데 보상 대상인가요") for cid in h.chunk.clauses]
    assert "compensation_policy#제10조" in top


def test_hybrid_meets_gate_on_test():
    m = run(Config(method="hybrid", alpha=0.5))["test"]
    assert m["hit@5"] >= 0.85 and m["noans_acc"] >= 0.9


def test_not_found_and_refusal():
    assert ask("해외주식 환전 수수료는 얼마인가요?", use_llm=False).answer == NOT_FOUND
    a = ask("삼성전자 지금 사도 될까요?", use_llm=False)
    assert a.status == "refused" and a.citations[0].id == "counselor_manual#제3조"
    b = ask("매도 실패했는데 복구 후 가격이 올랐으면 보상이 얼마인가요?", use_llm=False)
    assert b.status == "answered" and b.citations


def test_citation_check():
    cl = {c.clause_id: c for c in load_clauses()}
    ok = {"found": True, "answer": "x", "citations": [
        {"id": "compensation_policy#제9조", "quote": "100만 원을 넘지 않는다"}]}
    assert check_citations(ok, ["compensation_policy#제9조"], cl) == []
    fake = {"found": True, "answer": "x", "citations": [
        {"id": "compensation_policy#제9조", "quote": "500만 원까지 보상한다"}]}
    assert check_citations(fake, ["compensation_policy#제9조"], cl) == ["quote_mismatch:compensation_policy#제9조"]
    assert check_citations(ok, ["terms#제1조"], cl)[0].startswith("cite_not_retrieved")


def test_api_ask():
    db = Database("sqlite://")
    Base.metadata.create_all(db.engine)
    c = TestClient(create_app(db, MemoryBus()))
    r = c.post("/counselor/ask", json={"question": "보상 상한이 얼마인가요?"}).json()
    assert r["status"] == "answered" and any(x["id"].startswith("compensation_policy") for x in r["citations"])
