#!/usr/bin/env bash
# MLflow production alias 를 다시 읽도록 predictor 를 롤링 재시작하고 Ready 까지 대기.
# `kubectl rollout restart` 는 KServe 컨트롤러가 Deployment 를 되돌려 버려 동작하지 않는다.
# 대신 InferenceService 의 predictor 어노테이션을 바꿔 새 revision(ReplicaSet)을 만든다.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
K="kubectl --context kind-mts-guardian -n serving"
$K patch isvc incident-detector --type merge \
  -p "{\"spec\":{\"predictor\":{\"annotations\":{\"mts/restartedAt\":\"$(date +%s)\"}}}}" >/dev/null
sleep 5
$K rollout status deploy/incident-detector-predictor --timeout=240s | tail -1
$K wait isvc/incident-detector --for=condition=Ready --timeout=120s >/dev/null
POD=$($K get pods -l serving.kserve.io/inferenceservice=incident-detector --sort-by=.metadata.creationTimestamp -o name | tail -1)
echo "restarted $POD; loaded: $($K logs "$POD" | grep 'loaded models' | tail -1 | sed 's/.*loaded //')"
