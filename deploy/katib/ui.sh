#!/usr/bin/env bash
# Katib UI(katib-ui)를 http://127.0.0.1:8094/katib/ 로 백그라운드 포트포워딩 (PID: /tmp/katib-ui.pid)
export PATH="$HOME/.local/bin:$PATH"
PIDFILE=/tmp/katib-ui.pid
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDFILE")"; exit 0
fi
nohup kubectl --context kind-mts-guardian -n kubeflow port-forward svc/katib-ui 8094:80 --address 127.0.0.1 >/tmp/katib-ui.log 2>&1 &
echo $! > "$PIDFILE"
sleep 2
echo "pid $(cat "$PIDFILE") -> http://127.0.0.1:8094/katib/"
