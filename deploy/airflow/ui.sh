#!/usr/bin/env bash
# Airflow UI 를 http://localhost:8091 로 백그라운드 포트포워딩 (PID: /tmp/airflow-ui.pid)
# 로그인: admin / admin (개발 전용)
export PATH="$HOME/.local/bin:$PATH"
PIDFILE=/tmp/airflow-ui.pid
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDFILE")"; exit 0
fi
SVC=airflow-api-server
kubectl -n airflow get svc "$SVC" >/dev/null 2>&1 || SVC=airflow-webserver
nohup kubectl -n airflow port-forward "svc/$SVC" 8091:8080 --address 127.0.0.1 >/tmp/airflow-ui.log 2>&1 &
echo $! > "$PIDFILE"
sleep 2
echo "pid $(cat "$PIDFILE") -> http://localhost:8091 ($SVC)"
