# ML 컴포넌트 이미지: 데이터 공장 + 감지 입력값 코드 + 고정 버전 ML 라이브러리
# (컴포넌트마다 런타임 pip 설치를 하지 않아 빠르고 재현 가능)
FROM python:3.12-slim
RUN pip install --no-cache-dir pandas==2.2.3 numpy==2.1.3 scikit-learn==1.5.2 \
      mlflow-skinny==3.18.0 kfp==2.18.2 \
 && useradd -u 10001 -m app
WORKDIR /app
COPY src/ /app/src/
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
USER 10001
