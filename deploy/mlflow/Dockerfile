# 공식 MLflow 이미지에는 PostgreSQL 드라이버가 없어 psycopg2-binary 를 추가하고, non-root(uid 1000)로 실행한다.
ARG MLFLOW_VERSION=3.18.0
FROM ghcr.io/mlflow/mlflow:v${MLFLOW_VERSION}
RUN pip install --no-cache-dir psycopg2-binary==2.9.10 \
 && useradd -u 1000 -m -d /home/mlflow mlflow \
 && mkdir -p /mlflow/artifacts && chown -R 1000:1000 /mlflow
USER 1000
WORKDIR /home/mlflow
