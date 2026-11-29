# MLflow production alias 모델을 서빙하는 KServe 커스텀 predictor (non-root)
# 학습 컴포넌트(python:3.12-slim, sklearn 1.5.2, numpy 2.1.3)와 같은 버전으로 맞춰 pickle 호환 유지
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOME=/home/app
RUN useradd -u 1000 -m -d /home/app app
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app.py .
USER 1000
EXPOSE 8080
ENTRYPOINT ["python", "app.py"]
