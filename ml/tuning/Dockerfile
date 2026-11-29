# Katib 트라이얼 이미지 (IsolationForest 하이퍼파라미터 탐색용, non-root)
# 버전은 학습 컴포넌트(KFP)와 동일하게 맞춘다.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOME=/home/app
RUN pip install numpy==2.1.3 pandas==2.2.3 scikit-learn==1.5.2 \
 && useradd -u 1000 -m -d /home/app app
WORKDIR /app
COPY trial.py .
USER 1000
ENTRYPOINT ["python", "-u", "/app/trial.py"]
