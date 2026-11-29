#!/usr/bin/env bash
# Grafana → 127.0.0.1:8095, Prometheus → 127.0.0.1:8096 (백그라운드 포트포워딩). 사용: bash deploy/monitoring/ui.sh [stop]
export PATH="$HOME/.local/bin:$PATH"
CTX=kind-mts-guardian
NS=monitoring

stop_one() { [ -f "$1" ] && kill "$(cat "$1")" 2>/dev/null; rm -f "$1"; }
if [ "${1:-}" = "stop" ]; then stop_one /tmp/grafana-pf.pid; stop_one /tmp/prom-pf.pid; echo stopped; exit 0; fi

start_one() { # pidfile svc localport remoteport
  stop_one "$1"
  nohup kubectl --context $CTX -n $NS port-forward --address 127.0.0.1 "svc/$2" "$3:$4" >/tmp/$2-pf.log 2>&1 &
  echo $! > "$1"
}
start_one /tmp/grafana-pf.pid kube-prometheus-stack-grafana 8095 80
start_one /tmp/prom-pf.pid kube-prometheus-stack-prometheus 8096 9090
sleep 3
echo "Grafana    http://127.0.0.1:8095  (로그인: admin / 비밀번호는 아래 명령)"
echo "Prometheus http://127.0.0.1:8096"
echo "  kubectl --context $CTX -n $NS get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d; echo"
curl -s -o /dev/null -w "grafana %{http_code}\n" http://127.0.0.1:8095/api/health
curl -s -o /dev/null -w "prometheus %{http_code}\n" http://127.0.0.1:8096/-/ready
