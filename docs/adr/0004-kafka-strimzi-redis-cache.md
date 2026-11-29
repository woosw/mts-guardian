# 0004. 메시지 큐는 Kafka(Strimzi), Redis는 캐시

**상황:** 앱 신호(텔레메트리)를 실시간으로 받아 1분 단위로 집계해야 한다. 장애 구간을 감지 모델을 바꾼 뒤 다시 돌려 비교하는 시연도 하고 싶다.

**결정:** **Apache Kafka 4.3 (KRaft 모드)**를 **Strimzi 1.3 오퍼레이터**로 운영한다. 노드 3개(controller+broker 겸용), 복제 3, min.insync 2. 토픽: `app-telemetry`(6p, 7일), `order-attempts`, `incident-events`. **Redis**는 큐가 아니라 캐시(알림 상태, 중복 업로드 방지 키)로 쓴다.

**이유**
- Kafka는 오프셋으로 **다시 읽기(replay)**가 되고, 소비자 그룹으로 워커를 늘릴 수 있다.
- 채용 공고에 가장 많이 나오는 메시지 큐다.
- Strimzi가 토픽·사용자·업그레이드를 선언형(YAML)으로 관리해 준다(0005).
- KRaft 모드라 ZooKeeper가 필요 없다.

**버린 대안**
- Redpanda: Kafka 호환이지만 이력서에서 "Kafka 호환"이라고 설명해야 한다.
- Redis Streams: 가볍지만 보관 기간·다시 읽기가 약하다.
- Kafka를 Helm 차트만으로 설치: 설치 후 운영(토픽, 순차 재시작)을 사람이 해야 한다.

**감수한 것:** 브로커 3개가 메모리 1.5GB를 예약한다. 로컬 개발은 docker-compose 단일 브로커로 가볍게 돌린다.
