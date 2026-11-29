# MTS Guardian: MTS 장애 손님 보호 시스템

앱이 멈춰 주문하지 못한 순간을 자동으로 기록하고, 장애를 먼저 감지해 피해 손님에게 연락하고,
공개 규칙으로 보상액을 계산해 원탭으로 수락받는 시스템의 MLOps/LLMOps 포트폴리오.

> **주의:** 모든 데이터는 합성 데이터와 공개 시세다. 이 저장소는 "파이프라인이 작동한다는 증거"이지 실서비스 성능이 아니다.

## 구조

```
backend/            FastAPI API + 워커 (Python 패키지 mts_guardian)
  src/mts_guardian/
    api/            손님·운영·상담원 API
    workers/        Redpanda 소비자 (집계, 대조, 보상, 추출)
    data_factory/   합성 데이터, 사고 심기, 공개 시세
    streaming/      1분 창 집계
    detection/      장애 감지 모델
    reconcile/      기기 기록 ↔ 서버 로그 대조
    rules/          보상 규칙 엔진 (버전 관리)
    llm/            멀티모달 청구서 추출, 민원 군집·요약
    rag/            상담원 도우미 (BM25 + pgvector)
    agent/          장애 원인 조사 에이전트 (LangGraph)
    serving/        모델 서빙 클라이언트 (KServe)
    monitoring/     드리프트, 경보 추이
frontend/           Next.js: customer(손님 MTS 화면) / ops(운영 콘솔) / counselor(상담원 도우미)
ml/                 Kubeflow Pipelines 파이프라인과 컴포넌트
deploy/
  kind/             로컬 쿠버네티스 클러스터 설정
  k8s/              backend, frontend, kserve, data(Redpanda·PostgreSQL) 매니페스트
  monitoring/       Prometheus, Grafana
prompts/  eval/datasets/  docs/adr/
```

## 플랫폼

kind (로컬 K8s) · Kubeflow Pipelines · Airflow · KServe · Katib · MLflow · Kafka(Strimzi) · Redis · PostgreSQL+pgvector · Prometheus/Grafana · Langfuse · GitHub Actions

## 실행 (WSL2 Ubuntu)

```bash
kind create cluster --config deploy/kind/cluster.yaml
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest
docker compose up -d   # 클러스터 이전 전 로컬 개발용
```
