# ML 컴포넌트 이미지: 데이터 공장 + 감지 입력값 코드 + 고정 버전 ML 라이브러리
# (컴포넌트마다 런타임 pip 설치를 하지 않아 빠르고 재현 가능)
# 0.4.0: RAG (kiwipiepy 형태소, sentence-transformers + torch CPU 로 bge-m3 임베딩·bge-reranker 재순위)
# 0.4.1: bge-m3 ONNX 내보내기·int8 동적 양자화 (onnx, onnxruntime CPU)
FROM python:3.12-slim
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir pandas==2.2.3 numpy==2.1.3 scikit-learn==1.5.2 \
      mlflow-skinny==3.18.0 kfp==2.18.2 kiwipiepy==0.24.1 sentence-transformers==6.3.0 \
      onnx==1.23.2 onnxruntime==1.32.0 \
 && useradd -u 10001 -m app
WORKDIR /app
COPY src/ /app/src/
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 HF_HOME=/home/app/.cache/huggingface
USER 10001
