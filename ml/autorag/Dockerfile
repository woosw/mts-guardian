# AutoRAG 전용 이미지 (구성 실험만. 서비스 경로에는 쓰지 않는다)
# 의존성이 커서(벡터 DB 클라이언트·UI·LLM 프레임워크 묶음) 백엔드·ML 이미지와 분리한다.
FROM python:3.12-slim
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir "AutoRAG[ko]==0.3.27" sentence-transformers==6.3.0 \
      llama-index-embeddings-huggingface==0.9.0 pandas==2.3.3 pyarrow==26.0.1 \
 && useradd -u 10001 -m app
WORKDIR /work
ENV HF_HOME=/home/app/.cache/huggingface PYTHONDONTWRITEBYTECODE=1
USER 10001
