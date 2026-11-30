# claim-anomaly KServe predictor (non-root). 학습과 같은 sklearn/numpy 버전 → cloudpickle 호환.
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
