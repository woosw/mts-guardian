# Airflow 커스텀 이미지: DAG를 이미지에 굽는다 (gitSync/hostPath 대신).
# 빌드 컨텍스트는 airflow/ 디렉터리 (deploy/airflow/build.sh 가 실행).
# 기반 이미지는 airflow 사용자(non-root)로 실행된다.
ARG AIRFLOW_VERSION=3.2.2
FROM apache/airflow:${AIRFLOW_VERSION}

# DAG에 필요한 것만 설치: KFP DAG 용 SDK
# kfp 를 그냥 설치하면 Airflow 가 쓰는 패키지(opentelemetry-api, kubernetes, oauthlib)를 바꿔
# Airflow 가 import 실패한다. kfp 는 kubernetes<31 을 요구하지만 Airflow(cncf-kubernetes)는 35 를 쓰므로
# 설치 후 Airflow 공식 constraints 의 버전으로 이 셋만 되돌린다 (KFP 클라이언트 호출에는 영향 없음).
ARG AIRFLOW_VERSION
ARG PYTHON_VERSION=3.13
RUN curl -fsSL "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt" -o /tmp/constraints.txt \
 && pip install --no-cache-dir "kfp==2.18.2" \
 && pip install --no-cache-dir --no-deps $(grep -iE '^(opentelemetry-api|kubernetes|oauthlib)==' /tmp/constraints.txt) \
 && python -c "import airflow, kfp, kubernetes; from kfp import Client; print('ok', airflow.__version__, kfp.__version__, kubernetes.__version__)"
# DAG 와 컴파일된 KFP 파이프라인 (build.sh 가 pipelines/ 를 채운다)
COPY --chown=airflow:0 dags/ /opt/airflow/dags/
COPY --chown=airflow:0 pipelines/ /opt/airflow/pipelines/