#!/usr/bin/env bash
# 각 노드에서 k8s 사용자가 비밀번호 없이 sudo를 쓰게 한다 (cluster-up.sh가 sudo를 씀).
# 사용자가 직접 실행: 노드마다 [sudo] password 를 한 번 입력.
#   bash deploy/kubeadm/sudo-nopass.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$HERE/inventory.env"
IPS="$CP_IP"; for w in $WORKERS; do IPS="$IPS ${w#*=}"; done
for ip in $IPS; do
  echo "== $ip"
  ssh -t -i "$SSH_KEY" "$SSH_USER@$ip" \
    "echo '$SSH_USER ALL=(ALL) NOPASSWD:ALL' | sudo tee /etc/sudoers.d/90-$SSH_USER >/dev/null && sudo chmod 440 /etc/sudoers.d/90-$SSH_USER && sudo visudo -c -q && sudo -k && sudo -n true && echo \"\$(hostname) sudo-nopass ok\""
done
