#!/usr/bin/env bash
# Langfuse 웹을 http://127.0.0.1:8097 로 백그라운드 포트포워딩 (PID: /tmp/langfuse-pf.pid)
export PATH="$HOME/.local/bin:$PATH"
PIDFILE=/tmp/langfuse-pf.pid
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDFILE")"; exit 0
fi
nohup kubectl --context kind-mts-guardian -n langfuse port-forward svc/langfuse-web 8097:3000 --address 127.0.0.1 >/tmp/langfuse-pf.log 2>&1 &
echo $! > "$PIDFILE"
sleep 2
echo "pid $(cat "$PIDFILE") -> http://127.0.0.1:8097"
