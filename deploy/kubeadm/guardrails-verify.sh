#!/usr/bin/env bash
# guardrails.yaml 적용 확인: 기본값이 붙는지, 쿼터 집계, ephemeral 한도 초과 시 축출(evict)되는지.
set -euo pipefail
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/mts-kubeadm.conf}"
NS=mts-guardian

echo "== 1. 쿼터 사용량"
kubectl -n $NS describe resourcequota ns-quota | sed -n '/Resource/,$p'
kubectl -n kafka describe resourcequota ns-quota | sed -n '/Resource/,$p'

echo "== 2. 새 파드에 기본 ephemeral 한도가 붙는지 (백엔드 재시작 후)"
kubectl -n $NS get pods -o json 2>/dev/null | python3 -c '
import json,sys
for p in json.load(sys.stdin)["items"]:
    for c in p["spec"]["containers"]:
        r=c["resources"]; print(" ",p["metadata"]["name"][:40], r.get("limits",{}).get("ephemeral-storage"), r.get("requests",{}).get("ephemeral-storage"))'

echo "== 3. 한도 초과 시 축출: 임시 디스크 한도 100Mi 파드에 200MB 쓰기"
kubectl -n $NS delete pod eph-test --ignore-not-found --wait=true >/dev/null
cat <<'EOF' | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata: { name: eph-test, namespace: mts-guardian, labels: { app: eph-test } }
spec:
  restartPolicy: Never
  securityContext: { runAsNonRoot: true, runAsUser: 10001, seccompProfile: { type: RuntimeDefault } }
  containers:
    - name: fill
      image: busybox:1.37
      command: ["sh", "-c", "dd if=/dev/zero of=/scratch/fill bs=1M count=200; sleep 600"]
      resources:
        requests: { cpu: 10m, memory: 16Mi, ephemeral-storage: 50Mi }
        limits:   { memory: 32Mi, ephemeral-storage: 100Mi }
      volumeMounts: [{ name: scratch, mountPath: /scratch }]
      securityContext: { allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: { drop: [ALL] } }
  volumes: [{ name: scratch, emptyDir: {} }]
EOF
# kubelet은 약 10초 주기로 디스크 사용량을 본다
for i in $(seq 1 18); do
  ph=$(kubectl -n $NS get pod eph-test -o jsonpath='{.status.phase}/{.status.reason}' 2>/dev/null || true)
  echo "  $((i*5))s $ph"
  [[ "$ph" == Failed/Evicted ]] && break
  sleep 5
done
kubectl -n $NS get pod eph-test -o jsonpath='{.status.message}{"\n"}' || true
kubectl -n $NS delete pod eph-test --ignore-not-found >/dev/null
