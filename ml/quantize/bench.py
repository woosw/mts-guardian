"""bge-m3 원본(sentence-transformers, torch) vs ONNX fp32 vs ONNX int8 비교.

측정
- 크기: 모델 파일 합계 (MB)
- 메모리: 로드 후 프로세스 RSS 증가분 (MB) — 변형마다 새 프로세스에서 잰다
- 지연: 질문 1건 임베딩 p50/p95 (ms, 워밍업 3회 뒤 30회), 조항 전체 임베딩 시간 (s)
- 일치도: 원본 대비 같은 문장 임베딩의 코사인 유사도 평균·최소
- 검색 품질: rag.evaluate.run — dense 단독, 운영 구성(hybrid 0.5 + bge-reranker-v2-m3) 의 dev/test 지표

실행: bash ml/quantize/run.sh bench
"""
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(os.environ.get("ONNX_ROOT", "/home/app/.cache/huggingface/onnx/bge-m3"))
VARIANTS = {"torch-fp32": "st:BAAI/bge-m3", "onnx-fp32": f"onnx:{ROOT}/fp32",
            "onnx-int8": f"onnx:{ROOT}/int8", "onnx-int8-matmul": f"onnx:{ROOT}/int8-matmul"}
QUERIES = ["장애 때문에 매수 주문이 안 됐는데 보상받을 수 있나요", "보상 금액은 어떻게 계산하나요",
           "체결 지연으로 손해를 봤습니다", "이의 제기는 언제까지 할 수 있나요", "앱이 멈춰서 매도를 못 했어요"]


def size_mb(spec: str) -> float:
    if spec.startswith("onnx:"):
        return sum(f.stat().st_size for f in Path(spec[5:]).glob("model.onnx*")) / 2**20
    hub = Path(os.environ.get("HF_HOME", "~/.cache/huggingface")).expanduser() / "hub" / "models--BAAI--bge-m3"
    # 캐시의 실제 파일은 확장자 없는 blob 이라 snapshot 링크를 따라가 safetensors 만 센다
    return sum(f.stat().st_size for f in hub.glob("snapshots/*/model.safetensors")) / 2**20


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def one(name: str) -> dict:
    """한 변형을 이 프로세스에서 잰다 (메모리를 섞지 않으려고 변형마다 새 프로세스)."""
    from mts_guardian.rag.chunk import load_clauses, make_chunks
    from mts_guardian.rag.evaluate import run
    from mts_guardian.rag.retrieve import Config, get_embedder

    spec = VARIANTS[name]
    base = rss_mb()
    t = time.time()
    emb = get_embedder(spec)
    load_s = time.time() - t
    for q in QUERIES[:3]:
        emb([q])
    lat = []
    for i in range(30):
        t = time.perf_counter()
        emb([QUERIES[i % len(QUERIES)]])
        lat.append((time.perf_counter() - t) * 1000)
    texts = [c.text for c in make_chunks(load_clauses(), "clause")]
    t = time.time()
    vecs = emb(texts)
    corpus_s = time.time() - t
    np.save(f"/tmp/vec_{name}.npy", vecs)
    out = {"variant": name, "size_mb": round(size_mb(spec)), "load_s": round(load_s, 1),
           "rss_mb": round(rss_mb() - base), "q_p50_ms": round(float(np.percentile(lat, 50)), 1),
           "q_p95_ms": round(float(np.percentile(lat, 95)), 1), "corpus_s": round(corpus_s, 1),
           "n_chunks": len(texts)}
    for label, cfg in {"dense": Config(method="dense", embedder=spec),
                       "prod": Config(method="hybrid", alpha=0.5, embedder=spec,
                                      reranker="st:BAAI/bge-reranker-v2-m3")}.items():
        r = run(cfg, "clause")
        for split in ("dev", "test"):
            m = r[split]
            for k in ("hit@5", "hit@1", "mrr", "noans_acc", "cite_acc"):
                if k in m:
                    out[f"{label}_{split}_{k}"] = round(m[k], 3)
    return out


def main() -> None:
    if len(sys.argv) > 1:  # 자식 프로세스
        print("RESULT " + json.dumps(one(sys.argv[1])), flush=True)
        return
    rows = []
    for name in VARIANTS:
        p = subprocess.run([sys.executable, __file__, name], capture_output=True, text=True)
        line = next((x for x in p.stdout.splitlines() if x.startswith("RESULT ")), None)
        if line is None:
            print(name, "FAILED\n", p.stderr[-2000:])
            continue
        rows.append(json.loads(line[7:]))
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    ref = np.load("/tmp/vec_torch-fp32.npy")
    for r in rows:
        v = np.load(f"/tmp/vec_{r['variant']}.npy")
        cos = (ref * v).sum(1)
        r["cos_mean"], r["cos_min"] = round(float(cos.mean()), 4), round(float(cos.min()), 4)
    out = Path(os.environ.get("BENCH_OUT", "ml/quantize/results.json"))
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    keys = ["variant", "size_mb", "rss_mb", "load_s", "q_p50_ms", "q_p95_ms", "corpus_s", "cos_mean",
            "cos_min", "dense_test_hit@5", "dense_test_mrr", "prod_test_hit@5", "prod_test_noans_acc",
            "prod_test_cite_acc"]
    print("\n| " + " | ".join(keys) + " |\n|" + "---|" * len(keys))
    for r in rows:
        print("| " + " | ".join(str(r.get(k, "")) for k in keys) + " |")


if __name__ == "__main__":
    main()
