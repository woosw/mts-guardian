"""하이브리드 검색: BM25(한국어 형태소) + 의미 검색(벡터) → (선택) 재순위.

구성 요소는 모두 갈아 끼울 수 있게 두고, 어느 조합을 쓸지는 실험(ml/analysis/sweep_rag.py, AutoRAG)으로 고른다.
- 토크나이저: kiwipiepy 가 있으면 형태소, 없으면 단어 + 한글 2글자 조각 (테스트·경량 환경)
- 임베딩: hash(테스트용, 외부 모델 없음) / st:<모델>(sentence-transformers, 예: st:BAAI/bge-m3)
          / http(게이트웨이·KServe의 OpenAI 호환 /v1/embeddings, 별칭 `embed`)
- 재순위: st:<모델> (CrossEncoder, 예: st:BAAI/bge-reranker-v2-m3) — 상위 rerank_top 개만
- 벡터 저장: 메모리(numpy). Postgres면 store.PgVectorStore 로 같은 조각을 pgvector 에 넣어 조회한다.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .chunk import Chunk

# ---- 토크나이저 ----
_STOP_TAGS = ("J", "E", "SF", "SP", "SS", "SE", "SO", "SW", "X")  # 조사·어미·문장부호·접사 제외
_UNITS = {"월", "일", "시", "분", "년", "조", "명", "원"}  # 숫자와 붙여 한 토큰으로 (6월, 18일, 제8조)


@lru_cache(maxsize=1)
def _kiwi():
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        return None
    return Kiwi()


def tokenize(text: str) -> list[str]:
    k = _kiwi()
    if k is not None:
        out: list[str] = []
        prev_num = False
        for t in k.tokenize(text):
            if prev_num and t.form in _UNITS:
                out[-1] += t.form
            elif not t.tag.startswith(_STOP_TAGS):
                out.append(t.form.lower())
            prev_num = t.tag == "SN"
        return out
    text = re.sub(r"(\d+)\s*(월|일|시|분|년|조)", r"\1\2", text)
    words = re.findall(r"[0-9A-Za-z]+|[가-힣]+", text.lower())
    out = []
    for w in words:
        if re.fullmatch(r"[가-힣]+", w) and len(w) > 1:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            out.append(w)
    return out


def tokenizer_name() -> str:
    return "kiwi" if _kiwi() is not None else "bigram"


# ---- BM25 (Okapi) ----
class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, q: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for t in set(q):
            if t not in self.idf:
                continue
            f = np.array([tf.get(t, 0) for tf in self.tf], dtype=float)
            s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len / self.avg))
        return s


# ---- 임베딩 ----
class HashEmbedder:
    """글자 2·3-gram 해시 벡터. 모델 없이 도는 '의미 검색 흉내' (테스트·기준선)."""
    name = "hash"

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def __call__(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            t = re.sub(r"\s+", " ", t.lower())
            for n in (2, 3):
                for j in range(len(t) - n + 1):
                    h = int.from_bytes(hashlib.blake2b(t[j:j + n].encode(), digest_size=4).digest(), "little")
                    out[i, h % self.dim] += 1.0
        return _norm(out)


class STEmbedder:
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer
        self.name = f"st:{model}"
        self.m = SentenceTransformer(model, device="cpu")

    def __call__(self, texts: list[str]) -> np.ndarray:
        return _norm(np.asarray(self.m.encode(texts, batch_size=16, normalize_embeddings=True)))


class ONNXEmbedder:
    """onnxruntime 으로 도는 bge-m3 (ml/quantize/bge_m3.py 가 만든 폴더: model.onnx + 토크나이저).

    bge-m3 dense 임베딩 = 마지막 은닉층의 [CLS] 벡터를 정규화. fp32 / int8(동적 양자화) 둘 다 같은 코드.
    """

    def __init__(self, folder: str, threads: int = 0):
        import onnxruntime as ort
        from transformers import AutoTokenizer
        self.name = f"onnx:{folder}"
        self.tok = AutoTokenizer.from_pretrained(folder)
        so = ort.SessionOptions()
        if threads:
            so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(f"{folder}/model.onnx", so, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}

    def __call__(self, texts: list[str], batch_size: int = 16) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch_size):
            enc = self.tok(texts[i:i + batch_size], padding=True, truncation=True, max_length=512,
                           return_tensors="np")
            feed = {k: v.astype(np.int64) for k, v in enc.items() if k in self.inputs}
            out.append(self.sess.run(None, feed)[0][:, 0])  # [CLS]
        return _norm(np.concatenate(out).astype(np.float32))


class HTTPEmbedder:
    """OpenAI 호환 /v1/embeddings (LiteLLM 게이트웨이 별칭 `embed` → KServe bge-m3)."""

    def __init__(self, url: str | None = None, model: str = "embed"):
        self.url = (url or os.environ["EMBED_URL"]).rstrip("/") + "/v1/embeddings"
        self.model, self.name = model, f"http:{model}"

    def __call__(self, texts: list[str]) -> np.ndarray:
        req = urllib.request.Request(self.url, method="POST", data=json.dumps(
            {"model": self.model, "input": texts}).encode(), headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get('LLM_API_KEY', '')}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)["data"]
        return _norm(np.array([d["embedding"] for d in sorted(data, key=lambda d: d["index"])],
                              dtype=np.float32))


def _norm(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)


@lru_cache(maxsize=4)
def get_embedder(spec: str):
    if spec == "hash":
        return HashEmbedder()
    if spec.startswith("st:"):
        return STEmbedder(spec[3:])
    if spec.startswith("onnx:"):
        return ONNXEmbedder(spec[5:])
    if spec.startswith("http"):
        return HTTPEmbedder(model=spec.split(":", 1)[1] if ":" in spec else "embed")
    raise ValueError(spec)


@lru_cache(maxsize=2)
def get_reranker(spec: str):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(spec.removeprefix("st:"), device="cpu")


# ---- 검색기 ----
@dataclass
class Hit:
    chunk: Chunk
    score: float  # 최종 순위 점수
    bm25: float
    dense: float


@dataclass
class Config:
    method: str = "hybrid"  # bm25 / dense / hybrid
    alpha: float = 0.5  # hybrid: 의미 검색 가중치 (0~1)
    embedder: str = "hash"
    reranker: str | None = None
    rerank_top: int = 20
    top_k: int = 5

    def label(self) -> str:
        s = self.method + (f"(a={self.alpha})" if self.method == "hybrid" else "")
        if self.method != "bm25":
            s += f"/{self.embedder}"
        return s + (f"+rr:{self.reranker.split('/')[-1]}" if self.reranker else "")


def _minmax(x: np.ndarray) -> np.ndarray:
    lo, hi = float(x.min()), float(x.max())
    return np.zeros_like(x) if hi - lo < 1e-12 else (x - lo) / (hi - lo)


class Retriever:
    def __init__(self, chunks: list[Chunk], cfg: Config | None = None, vectors: np.ndarray | None = None):
        self.chunks, self.cfg = chunks, cfg or Config()
        self.bm25 = BM25([tokenize(c.text) for c in chunks])
        self.vectors = None
        if self.cfg.method != "bm25":
            self.vectors = vectors if vectors is not None else get_embedder(self.cfg.embedder)(
                [c.text for c in chunks])

    def search(self, query: str, k: int | None = None) -> list[Hit]:
        k = k or self.cfg.top_k
        c = self.cfg
        b = self.bm25.scores(tokenize(query))
        d = (self.vectors @ get_embedder(c.embedder)([query])[0]) if self.vectors is not None else np.zeros_like(b)
        score = {"bm25": b, "dense": d}.get(c.method)
        if score is None:
            score = c.alpha * _minmax(d) + (1 - c.alpha) * _minmax(b)
        order = np.argsort(-score)
        if c.reranker:
            cand = list(order[:c.rerank_top])
            rr = get_reranker(c.reranker).predict([(query, self.chunks[i].text) for i in cand])
            pairs = sorted(zip(cand, rr), key=lambda p: -p[1])[:k]
            return [Hit(self.chunks[i], float(s), float(b[i]), float(d[i])) for i, s in pairs]
        return [Hit(self.chunks[i], float(score[i]), float(b[i]), float(d[i])) for i in order[:k]]


def confidence(hits: list[Hit], cfg: Config, n_query_tokens: int) -> float:
    """'문서에 없음' 판단용 점수. 재순위가 있으면 재순위 점수, 의미 검색이 있으면 최고 코사인,
    BM25만 쓰면 질의 토큰당 BM25 점수."""
    if not hits:
        return 0.0
    if cfg.reranker:
        return hits[0].score
    if cfg.method != "bm25":
        return max(h.dense for h in hits)
    return hits[0].bm25 / max(1, n_query_tokens)
