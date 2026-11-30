# claim-anomaly KFP 컴포넌트 이미지: mts-ml:0.3.1(sklearn 1.5.2, mlflow-skinny 3.18.0)
# + 최신 백엔드 소스(입력값 원본 mts_guardian.review.features) + ml/claim_anomaly. 새 라이브러리는 없다.
# 빌드: bash ml/claim_anomaly/build.sh  (빌드 컨텍스트 = 저장소 루트)
FROM localhost:5001/mts-ml:0.3.1
COPY --chown=10001 backend/src/ /app/src/
COPY --chown=10001 ml/claim_anomaly/ /app/ml/claim_anomaly/
ENV PYTHONPATH=/app/src:/app/ml
