# claim-anomaly KFP 컴포넌트 이미지: mts-ml:0.3.1(데이터 공장·reconcile, sklearn 1.5.2, mlflow-skinny 3.18.0)
# + ml/claim_anomaly 패키지. 새 라이브러리는 없다.
# 빌드: bash ml/claim_anomaly/build.sh
FROM localhost:5001/mts-ml:0.3.1
COPY --chown=10001 claim_anomaly/ /app/ml/claim_anomaly/
ENV PYTHONPATH=/app/src:/app/ml
