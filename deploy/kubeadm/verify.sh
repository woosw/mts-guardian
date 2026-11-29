#!/usr/bin/env bash
# kubeadm 클러스터 확인: 노드, 파드 네트워크(노드 간 통신), LoadBalancer IP, PVC.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export KUBECONFIG="$HOME/.kube/mts-kubeadm.conf"
NS=verify-kubeadm
kubectl get nodes
kubectl create ns "$NS" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$NS" apply -f - <<'EOF' >/dev/null
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: data}
spec: {accessModes: [ReadWriteOnce], resources: {requests: {storage: 100Mi}}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: web}
spec:
  replicas: 2
  selector: {matchLabels: {app: web}}
  template:
    metadata: {labels: {app: web}}
    spec:
      topologySpreadConstraints:
        - {maxSkew: 1, topologyKey: kubernetes.io/hostname, whenUnsatisfiable: DoNotSchedule, labelSelector: {matchLabels: {app: web}}}
      containers:
        - name: web
          image: nginxinc/nginx-unprivileged:1.29-alpine
          ports: [{containerPort: 8080}]
          securityContext: {runAsNonRoot: true, allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
---
apiVersion: v1
kind: Service
metadata: {name: web}
spec: {type: LoadBalancer, selector: {app: web}, ports: [{port: 80, targetPort: 8080}]}
---
apiVersion: v1
kind: Pod
metadata: {name: pvc-writer}
spec:
  restartPolicy: Never
  containers:
    - name: w
      image: busybox:1.37
      command: [sh, -c, "echo ok > /data/f && cat /data/f"]
      volumeMounts: [{name: d, mountPath: /data}]
  volumes: [{name: d, persistentVolumeClaim: {claimName: data}}]
EOF
kubectl -n "$NS" rollout status deploy/web --timeout=180s
kubectl -n "$NS" get pods -o wide --no-headers | awk '{print "  pod", $1, $7}'
for i in $(seq 1 30); do
  LB=$(kubectl -n "$NS" get svc web -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
  [ -n "$LB" ] && break; sleep 2
done
echo "  LoadBalancer IP: ${LB:-없음}"
[ -n "${LB:-}" ] && curl -s -o /dev/null -w "  LB HTTP %{http_code}\n" "http://$LB/"
kubectl -n "$NS" wait --for=jsonpath='{.status.phase}'=Succeeded pod/pvc-writer --timeout=120s >/dev/null
echo "  PVC: $(kubectl -n "$NS" logs pvc-writer)"
echo "정리: kubectl delete ns $NS"
