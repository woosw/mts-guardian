# 설계 결정 기록 (ADR)

한 결정당 한 장. 형식: **상황 → 결정 → 이유 → 버린 대안 → 감수한 것**.
면접 질문 "왜 이걸 썼나요?"에 대한 답이 여기 있다.

| 번호 | 결정 |
|---|---|
| [0001](0001-kind-dev-kubeadm-deploy.md) | 개발은 kind, 배포는 Hyper-V kubeadm |
| [0002](0002-kfp-standalone.md) | Kubeflow 전체 대신 Pipelines 단독 + 필요한 부품만 |
| [0003](0003-airflow-and-kfp-split.md) | Airflow는 데이터·스케줄, KFP는 ML |
| [0004](0004-kafka-strimzi-redis-cache.md) | 메시지 큐는 Kafka(Strimzi), Redis는 캐시 |
| [0005](0005-operator-vs-helm.md) | 상태 있는 시스템은 오퍼레이터, 우리 앱은 Helm |
| [0006](0006-container-privileges.md) | docker 그룹은 개발 한정, 클러스터 안 빌드는 Kaniko |
| [0007](0007-mlflow-storage.md) | MLflow: Postgres + 프록시 아티팩트(PVC) |
| [0008](0008-kserve-raw-alias-rollback.md) | KServe Raw 모드 + MLflow 별칭 롤백 |
| [0009](0009-airflow-baked-dags.md) | Airflow DAG는 이미지에 포함 |
| [0010](0010-llm-gateway-litellm.md) | 모든 LLM 호출은 LiteLLM 게이트웨이를 거친다 |
| [0011](0011-security-baseline.md) | 보안 기준선: 최소 권한, 기본 거부, 비밀은 한곳에, 모든 변경은 기록 |

모두 2026-11-29 결정.
