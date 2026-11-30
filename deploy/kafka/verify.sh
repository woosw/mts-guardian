#!/usr/bin/env bash
# Kafka 송수신 검증: 메시지 3개 생산 -> 처음부터 3개 소비
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
CTX="${CTX:-kind-mts-guardian}"   # kubeadm: KUBECONFIG=~/.kube/mts-kubeadm.conf CTX=kubernetes-admin@kubernetes
IMG="${KAFKA_IMAGE:-quay.io/strimzi/kafka:1.3.1-kafka-4.3.2}"
BOOT=mts-kafka-kafka-bootstrap.kafka.svc:9092
TOPIC="${TOPIC:-incident-events}"
K="kubectl --context $CTX -n kafka"
$K delete pod kafka-producer kafka-consumer --ignore-not-found --wait=true >/dev/null
echo "[1/2] 생산"
printf 'verify-1\nverify-2\nverify-3\n' | $K run kafka-producer -i --image="$IMG" --rm=true --restart=Never -q -- \
  bin/kafka-console-producer.sh --bootstrap-server "$BOOT" --topic "$TOPIC"
echo "[2/2] 소비"
OUT=$($K run kafka-consumer -i --image="$IMG" --rm=true --restart=Never -q -- \
  bin/kafka-console-consumer.sh --bootstrap-server "$BOOT" --topic "$TOPIC" --from-beginning --max-messages 3 --timeout-ms 30000 2>/dev/null </dev/null)
echo "$OUT"
echo "$OUT" | grep -q verify- && echo "OK: 송수신 확인" || { echo "FAIL"; exit 1; }
