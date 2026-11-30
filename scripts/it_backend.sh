#!/usr/bin/env bash
# 백엔드 통합 검증: 실제 Postgres + Kafka(단일 브로커 KRaft) + API + 워커 2종을 컨테이너로 띄워
# "주문 시도 replay → 워커 적재 → 운영팀 장애 종료(API) → 보상 워커 제안 → 손님 수락" 을 확인한다.
# 끝나면 모두 지운다. 사용: scripts/it_backend.sh [--keep]
set -euo pipefail
cd "$(dirname "$0")/.."
NET=mtsg-it; IMG=mts-api:dev; PORT=18000
DB=postgresql+psycopg://guardian:guardian@it-pg:5432/guardian
KB=it-kafka:9092
cleanup() { docker rm -f it-pg it-kafka it-api it-w-att it-w-inc >/dev/null 2>&1 || true; docker network rm $NET >/dev/null 2>&1 || true; }
[ "${1:-}" = "--keep" ] || trap cleanup EXIT
cleanup

echo "== build"; docker build -q --build-context prompts=prompts -f backend/Dockerfile.api -t $IMG backend >/dev/null
docker network create $NET >/dev/null
docker run -d --name it-pg --network $NET -e POSTGRES_USER=guardian -e POSTGRES_PASSWORD=guardian \
  -e POSTGRES_DB=guardian postgres:17 >/dev/null
docker run -d --name it-kafka --network $NET \
  -e KAFKA_NODE_ID=1 -e KAFKA_PROCESS_ROLES=broker,controller \
  -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 \
  -e KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://it-kafka:9092 \
  -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT \
  -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER -e KAFKA_CONTROLLER_QUORUM_VOTERS=1@it-kafka:9093 \
  -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 -e KAFKA_NUM_PARTITIONS=3 apache/kafka:3.9.0 >/dev/null
until docker exec it-pg pg_isready -U guardian -q; do sleep 1; done
until docker exec it-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list >/dev/null 2>&1; do sleep 2; done
for t in order-attempts incident-events order-attempts.dlq incident-events.dlq; do
  docker exec it-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic $t --partitions 3 >/dev/null
done

run() { docker run --rm --network $NET -e DATABASE_URL=$DB -e KAFKA_BOOTSTRAP=$KB -v "$PWD/data":/app/data "$@"; }
echo "== migrate"
mkdir -p backend/migrations/versions
if ! ls backend/migrations/versions/*.py >/dev/null 2>&1; then
  run -u "$(id -u)" -v "$PWD/backend/migrations":/app/migrations $IMG alembic revision --autogenerate -m "initial schema" | tail -1
fi
run -v "$PWD/backend/migrations":/app/migrations $IMG alembic upgrade head 2>&1 | tail -1

echo "== seed (장애는 종료 전, 주문 시도는 Kafka로)"
D=data/generated/20261127_seed42
[ -f $D/claims.jsonl ] || docker run --rm -u "$(id -u)" -v "$PWD":/work -w /work -e PYTHONPATH=backend/src python:3.12-slim \
  python -m mts_guardian.data_factory.ground_truth --date 2026-11-27 --seed 42 --out data/generated >/dev/null
run $IMG python -m mts_guardian.loader /app/$D --open --no-attempts

echo "== workers + api"
for w in att:attempts inc:incidents; do
  docker run -d --name it-w-${w%%:*} --network $NET -e DATABASE_URL=$DB -e KAFKA_BOOTSTRAP=$KB $IMG \
    python -m mts_guardian.workers.run ${w##*:} >/dev/null
done
docker run -d --name it-api --network $NET -p 127.0.0.1:$PORT:8000 -e DATABASE_URL=$DB -e KAFKA_BOOTSTRAP=$KB $IMG >/dev/null
until curl -sf localhost:$PORT/healthz >/dev/null; do sleep 1; done

echo "== replay order-attempts"
run $IMG python -m mts_guardian.workers.replay /app/$D
EXPECT=$(wc -l < $D/order_attempts.jsonl)
for i in $(seq 1 60); do
  N=$(docker exec it-pg psql -U guardian -tAc "select count(*) from order_attempts"); [ "$N" = "$EXPECT" ] && break; sleep 1
done
echo "attempts in db: $N / $EXPECT"

echo "== 운영팀 장애 종료 (API)"
python3 - "$D" "$PORT" <<'PY'
import json, sys, urllib.request
d, port = sys.argv[1], sys.argv[2]
for line in open(f"{d}/incidents.jsonl", encoding="utf-8"):
    inc = json.loads(line)
    req = urllib.request.Request(f"http://localhost:{port}/ops/incidents/{inc['incident_id']}/close",
        data=json.dumps({"end": inc["end"]}).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Role": "ops"})
    print(inc["incident_id"], urllib.request.urlopen(req).status)
PY
EXPECT_D=$(docker exec it-pg psql -U guardian -tAc "select count(distinct (customer_id, incident_id)) from order_attempts where incident_id is not null and status='failed'")
for i in $(seq 1 60); do
  ND=$(docker exec it-pg psql -U guardian -tAc "select count(*) from decisions"); [ "$ND" = "$EXPECT_D" ] && break; sleep 1
done
echo "decisions: $ND / $EXPECT_D"
docker exec it-pg psql -U guardian -tAc "select incident_id, count(*), sum(amount), sum(capped::int) from decisions group by 1 order by 1"

echo "== 손님 원탭 수락"
CID=$(docker exec it-pg psql -U guardian -tAc "select customer_id from decisions where amount>0 order by id limit 1")
DID=$(docker exec it-pg psql -U guardian -tAc "select id from decisions where customer_id='$CID' order by id limit 1")
curl -s -X POST localhost:$PORT/me/decisions/$DID -H "X-Customer-Id: $CID" -H 'Content-Type: application/json' -d '{"action":"accept"}' | head -c 200; echo
echo "== decision_offered 이벤트 수 / DLQ"
docker exec it-kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic incident-events --from-beginning --timeout-ms 5000 2>/dev/null | grep -c decision_offered || true
docker exec it-kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server localhost:9092 --topic 'order-attempts.dlq|incident-events.dlq' 2>/dev/null | awk -F: '{s+=$3} END {print "dlq messages:", s+0}'
docker exec it-pg psql -U guardian -tAc "select action, count(*) from audit_log group by 1 order by 1"
echo "== worker logs (tail)"; docker logs --tail 3 it-w-inc 2>&1
