#!/usr/bin/env bash
# incident-detector 예측 서비스를 http://127.0.0.1:8093 으로 백그라운드 포트포워딩 (PID: /tmp/kserve-pf.pid)
export PATH="$HOME/.local/bin:$PATH"
PIDFILE=/tmp/kserve-pf.pid
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "already running: pid $(cat "$PIDFILE")"; exit 0
fi
# raw 모드: 서비스 이름은 <isvc>-predictor
nohup kubectl --context kind-mts-guardian -n serving port-forward svc/incident-detector-predictor 8093:80 --address 127.0.0.1 >/tmp/kserve-pf.log 2>&1 &
echo $! > "$PIDFILE"
sleep 2
echo "pid $(cat "$PIDFILE") -> http://127.0.0.1:8093/v1/models/incident-detector:predict"
