#!/usr/bin/env bash
# kubeadm E2E: 차트 설치 -> /healthz -> 합성 주문 시도 replay -> DB 적재 -> 장애 종료 -> 보상 제안 -> 원탭 수락
# 실행(WSL): bash deploy/helm/mts-backend/e2e-kubeadm.sh
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export KUBECONFIG=$HOME/.kube/mts-kubeadm.conf
[ "$(kubectl config current-context)" = kind-kind ] && exit 1
cd /mnt/c/finllm/mts-guardian
NS=mts-guardian; K="kubectl -n $NS"; D=data/generated/20261127_seed42
PSQL() { $K exec postgres-0 -- psql -U guardian -d guardian -tAc "$1"; }

echo "== helm install"
helm upgrade --install mts-backend deploy/helm/mts-backend -n $NS --wait --timeout 5m
$K get pods -o wide --no-headers | awk '{print $1,$2,$3,$7}'
kubectl -n kafka get kafkatopic order-attempts order-attempts.dlq incident-events incident-events.dlq --no-headers | awk '{print $1,$NF}'

IP=$($K get svc backend-api -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
echo "== healthz http://$IP:8000"; curl -sf http://$IP:8000/healthz; echo

echo "== seed ë„êµ¬ íŒŒë“œ (emptyDirì— í•©ì„± ë°ì´í„°)"
$K delete pod mts-e2e --ignore-not-found --wait=true >/dev/null
cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: v1
kind: Pod
metadata: { name: mts-e2e, namespace: $NS }
spec:
  restartPolicy: Never
  securityContext: { runAsNonRoot: true, runAsUser: 10001, seccompProfile: { type: RuntimeDefault } }
  containers:
    - name: t
      image: mts-guardian/backend:dev
      imagePullPolicy: IfNotPresent
      command: ["sleep", "3600"]
      workingDir: /work
      envFrom: [{ configMapRef: { name: mts-backend-env } }, { secretRef: { name: mts-db } }]
      securityContext: { allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: { drop: [ALL] } }
      volumeMounts: [{ name: w, mountPath: /work }]
  volumes: [{ name: w, emptyDir: {} }]
EOF
$K wait pod/mts-e2e --for=condition=Ready --timeout=120s >/dev/null
tar -C data/generated -cf - 20261127_seed42 | $K exec -i mts-e2e -- tar -C /work -xf -
$K exec mts-e2e -- python -m mts_guardian.loader /work/20261127_seed42 --open --no-attempts | tail -2

echo "== replay order-attempts"
$K exec mts-e2e -- python -m mts_guardian.workers.replay /work/20261127_seed42
EXPECT=$(wc -l < $D/order_attempts.jsonl)
for i in $(seq 1 90); do N=$(PSQL "select count(*) from order_attempts"); [ "$N" = "$EXPECT" ] && break; sleep 2; done
echo "attempts in db: $N / $EXPECT"

echo "== ìž¥ì•  ì¢…ë£Œ (API)"
while read -r line; do
  ID=$(echo "$line" | python3 -c 'import json,sys;print(json.load(sys.stdin)["incident_id"])')
  END=$(echo "$line" | python3 -c 'import json,sys;print(json.load(sys.stdin)["end"])')
  curl -s -o /dev/null -w "$ID %{http_code}\n" -X POST http://$IP:8000/ops/incidents/$ID/close \
    -H 'X-Role: ops' -H 'Content-Type: application/json' -d "{\"end\":\"$END\"}"
done < $D/incidents.jsonl
EXPECT_D=$(PSQL "select count(distinct (customer_id, incident_id)) from order_attempts where incident_id is not null and status='failed'")
for i in $(seq 1 90); do ND=$(PSQL "select count(*) from decisions"); [ "$ND" = "$EXPECT_D" ] && break; sleep 2; done
echo "decisions: $ND / $EXPECT_D"
PSQL "select incident_id, count(*), sum(amount) from decisions group by 1 order by 1"
curl -s "http://$IP:8000/ops/decisions?status=offered" -H 'X-Role: ops' > /tmp/mtsb-out.json; head -c 300 /tmp/mtsb-out.json; echo

echo "== ì›íƒ­ ìˆ˜ë½"
CID=$(PSQL "select customer_id from decisions where amount>0 order by id limit 1")
DID=$(PSQL "select id from decisions where customer_id='$CID' order by id limit 1")
curl -s -X POST http://$IP:8000/me/decisions/$DID -H "X-Customer-Id: $CID" -H 'Content-Type: application/json' -d '{"action":"accept"}' > /tmp/mtsb-out.json; head -c 200 /tmp/mtsb-out.json; echo
$K delete pod mts-e2e --wait=false >/dev/null
