#!/usr/bin/env bash
# WSL에서 노드 접속용 SSH 키를 만들고 공개키를 출력한다 (개인키는 WSL ~/.ssh 밖으로 나가지 않음).
set -euo pipefail
KEY="$HOME/.ssh/mts_k8s"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
[ -f "$KEY" ] || ssh-keygen -t ed25519 -N "" -C "mts-k8s" -f "$KEY" >/dev/null
echo "아래 한 줄이 공개키입니다 (Ubuntu 설치 화면 'Import SSH key'가 아니라 설치 후 붙여 넣기용):"
cat "$KEY.pub"
