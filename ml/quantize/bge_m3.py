"""bge-m3 임베딩 모델 → ONNX(fp32) → int8 동적 양자화.

- 내보내기: transformers XLMRobertaModel 의 last_hidden_state (pooling 은 실행 쪽에서 [CLS])
- 양자화: onnxruntime quantize_dynamic, 가중치 int8(채널별), 활성값은 실행 때 동적으로
  MatMul(어텐션·FFN) + Gather(단어 임베딩 25만×1024, 모델 크기의 절반 가까이)
- 결과 폴더는 rag.retrieve.ONNXEmbedder 가 그대로 읽는다: RAG_EMBEDDER=onnx:<폴더>

실행: bash ml/quantize/run.sh export
"""
import argparse
import shutil
import time
from pathlib import Path


TOKENIZER_FILES = {"tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
                   "sentencepiece.bpe.model", "chat_template.jinja"}


def export_fp32(model_id: str, out: Path) -> None:
    import torch
    from transformers import AutoModel, AutoTokenizer

    out.mkdir(parents=True, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(model_id)
    tok.save_pretrained(out)
    base = AutoModel.from_pretrained(model_id, dtype=torch.float32).eval()

    class Wrap(torch.nn.Module):  # transformers 5 forward 는 위치 인자를 받지 않아 키워드로 감싼다
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask):
            return self.inner(input_ids=input_ids, attention_mask=attention_mask,
                              use_cache=False, return_dict=True).last_hidden_state

    m = Wrap(base).eval()
    enc = tok(["보상 기준 조항", "장애 시간 동안 주문이 실패했습니다"], padding=True, return_tensors="pt")
    args = (enc["input_ids"], enc["attention_mask"])
    axes = {"input_ids": {0: "batch", 1: "seq"}, "attention_mask": {0: "batch", 1: "seq"},
            "last_hidden_state": {0: "batch", 1: "seq"}}
    t = time.time()
    with torch.no_grad():
        # 2GB 가 넘어서(fp32 약 2.2GB) 가중치는 외부 파일(model.onnx.data)로 저장된다
        torch.onnx.export(m, args, str(out / "model.onnx"), input_names=["input_ids", "attention_mask"],
                          output_names=["last_hidden_state"], dynamic_axes=axes, opset_version=17,
                          dynamo=False, external_data=True)
    # 옛 내보내기는 텐서마다 파일을 따로 만든다 → model.onnx.data 하나로 합친다
    import onnx
    tok_files = {f.name for f in out.iterdir()}
    model = onnx.load(str(out / "model.onnx"), load_external_data=True)
    for f in list(out.iterdir()):
        if f.name not in TOKENIZER_FILES and f.is_file():
            f.unlink()
    onnx.save_model(model, str(out / "model.onnx"), save_as_external_data=True,
                    all_tensors_to_one_file=True, location="model.onnx.data", size_threshold=1024)
    print(f"fp32 export {time.time() - t:.0f}s -> {out} ({len(tok_files)} files merged)")


def quantize_int8(src: Path, out: Path, ops: list[str]) -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    out.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        if f.name in TOKENIZER_FILES:
            shutil.copy(f, out / f.name)
    t = time.time()
    quantize_dynamic(str(src / "model.onnx"), str(out / "model.onnx"), weight_type=QuantType.QInt8,
                     per_channel=True, op_types_to_quantize=ops)
    print(f"int8 quantize ({','.join(ops)}) {time.time() - t:.0f}s -> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="BAAI/bge-m3")
    ap.add_argument("--out", default="/home/app/.cache/huggingface/onnx/bge-m3")
    a = ap.parse_args()
    root = Path(a.out)
    if not (root / "fp32" / "model.onnx").exists():
        export_fp32(a.model, root / "fp32")
    quantize_int8(root / "fp32", root / "int8", ["MatMul", "Gather"])
    quantize_int8(root / "fp32", root / "int8-matmul", ["MatMul"])  # 단어 임베딩은 fp32 로 둔 비교군
