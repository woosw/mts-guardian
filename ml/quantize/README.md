# bge-m3 임베딩 양자화 (ONNX int8)

RAG 상담원 도우미의 임베딩 모델 `BAAI/bge-m3`(568M 파라미터, XLM-R large)를 ONNX로 내보내고 int8 동적 양자화를 했습니다. 같은 평가 세트로 원본과 비교했습니다.

## 방법
- 내보내기: `torch.onnx.export`(opset 17, 배치·길이 가변) → 가중치를 `model.onnx.data` 하나로 합침
- 양자화: `onnxruntime.quantization.quantize_dynamic`, 가중치 int8(채널별), 활성값은 실행 때 동적
  - `int8`: MatMul + Gather(단어 임베딩 25만×1024 포함)
  - `int8-matmul`: MatMul만 (비교군)
- 실행: `rag.retrieve.ONNXEmbedder`(`RAG_EMBEDDER=onnx:<폴더>`), [CLS] 벡터를 정규화
- sentence-transformers의 ONNX 기능(optimum-onnx)은 transformers 5.x와 맞지 않아(<4.58 요구) 쓰지 않음
- 라이브러리: onnx 1.23.2, onnxruntime 1.32.0 (ML 이미지 `mts-ml:0.4.1`)

```bash
bash ml/quantize/run.sh build    # 이미지
bash ml/quantize/run.sh export   # fp32 내보내기 + int8 두 가지 (약 3분)
bash ml/quantize/run.sh bench    # → ml/quantize/results.json
```

## 결과 (CPU 16코어 WSL2, 조항 76개, 평가 세트 dev/test)

| 변형 | 크기 | 질문 1건 p50 | p95 | 조항 76개 | 원본과 코사인(평균/최소) | dense test hit@5 / MRR | 운영 구성 test hit@5 / 근거없음 / 인용 |
|---|---|---|---|---|---|---|---|
| 원본 torch fp32 | 2,166MB | 118.5ms | 132.4ms | 13.9s | 1 / 1 | 0.96 / 0.813 | 1.00 / 1.00 / 1.00 |
| ONNX fp32 | 2,162MB | 59.5ms | 75.8ms | 12.4s | 1.0000 / 1.0000 | 0.96 / 0.813 | 1.00 / 1.00 / 1.00 |
| **ONNX int8** | **543MB** | **26.6ms** | **36.9ms** | **7.1s** | 0.985 / 0.981 | 0.96 / 0.793 | 1.00 / 1.00 / 1.00 |
| ONNX int8 (MatMul만) | 1,300MB | 25.9ms | 32.6ms | 7.3s | 0.985 / 0.980 | 0.88 / 0.755 | 1.00 / 1.00 / 1.00 |

운영 구성 = 형태소 BM25 + bge-m3 하이브리드(0.5) + bge-reranker-v2-m3 재순위, 임계값은 dev에서 정함.

## 해석
- **int8(MatMul+Gather)를 고름**: 크기 4.0배↓, 질문 지연 4.5배↓(원본 대비; ONNX fp32 대비 2.2배↓). 운영 구성 지표는 그대로입니다.
- 임베딩만 쓰는 dense 검색에서는 손실이 보입니다. test MRR 0.813 → 0.793, 근거 없음 판정 0.8 → 0.6(답 없는 test 질문이 적어 지표가 0.2 단위로 움직임). 재순위가 이 차이를 메웁니다. 재순위 없이 쓴다면 임계값을 다시 정해야 합니다.
- MatMul만 양자화하면 크기가 덜 줄고 dense 품질은 오히려 더 떨어졌습니다(0.88). 단어 임베딩 Gather 양자화가 품질을 크게 해치지 않는다는 뜻입니다. 메모리(RSS)도 이쪽이 더 컸습니다.
- ONNX fp32만으로도 2배 빨라졌습니다(그래프 최적화). 양자화는 그 위에 2.2배를 더했습니다.

## 한계
- 평가 세트가 작습니다(test hit@5가 0.04 단위, 근거 없음이 0.2 단위로 움직임). 차이 1~2건이 지표를 크게 흔듭니다.
- RSS는 프로세스 최대값이라 재순위 모델 메모리가 섞여 있습니다. 결과 JSON의 `rss_mb`는 참고용입니다.
- 지연의 대부분은 재순위(CrossEncoder, 질문당 수 초)입니다. 질문 하나를 끝까지 처리하는 속도를 줄이려면 재순위 모델도 같은 방식으로 양자화해야 합니다(다음 단계).
- 아직 서빙(KServe·게이트웨이 `embed`)에 반영하지 않았습니다. 백엔드에서는 `RAG_EMBEDDER=onnx:...`로 바로 쓸 수 있습니다.
