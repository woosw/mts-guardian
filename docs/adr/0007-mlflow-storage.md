# 0007. MLflow: Postgres + 프록시 아티팩트(PVC)

**상황:** 실험 기록과 모델 레지스트리(별칭 `staging`/`production`)가 필요하다. 흔한 구성은 Bitnami Postgres 차트 + MinIO(S3)다.

**결정:** **MLflow 3.18**을 직접 만든 Helm 차트(`deploy/helm/mlflow/`)로 배포한다. 백엔드 저장소는 공식 `postgres:17` 이미지, 모델 파일은 **MLflow 서버가 프록시하는 PVC**(`--serve-artifacts`)에 저장한다.

**이유**
- 2025년에 Bitnami 무료 이미지가 유료화·이전되었고, MinIO 커뮤니티 이미지 배포가 중단되었다. 둘 다 장기적으로 기대기 어렵다.
- 프록시 아티팩트를 쓰면 클라이언트(KFP 컴포넌트, KServe 예측 서버)가 S3 자격 증명 없이 MLflow HTTP만으로 모델을 올리고 받는다.

**버린 대안**
- MinIO: 이미지 공급 문제.
- KFP의 SeaweedFS 재사용: 시스템 간 결합이 생긴다.
- 커뮤니티 MLflow 차트: 원하는 구성(공식 Postgres 이미지, 프록시 아티팩트)을 깔끔하게 맞추기 어려웠다.

**감수한 것:** 모델 파일이 PVC 하나에 있어 확장성·내구성이 낮다. 실서비스라면 S3 호환 저장소로 바꾼다고 문서에 명시. MLflow 3의 작업 실행기는 메모리 부족으로 꺼 두었다(`MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`).
