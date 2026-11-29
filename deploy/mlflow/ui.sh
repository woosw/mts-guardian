#!/usr/bin/env bash
# MLflow UI 를 http://localhost:8092 로 백그라운드 포트포워딩 (PID: /tmp/mlflow-ui.pid)
export PATH="$HOME/.local/bin:$PATH"
PIDFILE=/tmp/mlflow-ui.pid
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDFILE")"; exit 0
fi
nohup kubectl --context kind-mts-guardian -n mlflow port-forward svc/mlflow 8092:5000 --address 127.0.0.1 >/tmp/mlflow-ui.log 2>&1 &
echo $! > "$PIDFILE"
sleep 2
echo "pid $(cat "$PIDFILE") -> http://localhost:8092"
