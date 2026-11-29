#!/usr/bin/env bash
# Helm을 ~/.local/bin 에 설치 (sudo 없이, 공식 배포본 + sha256 검증)
set -euo pipefail
REL=$(curl -fsSL https://api.github.com/repos/helm/helm/releases/latest)
V="${HELM_VERSION:-$(echo "$REL" | grep '"tag_name"' | head -1 | cut -d'"' -f4)}"
echo "helm version: $V"
T=$(mktemp -d)
cd "$T"
curl -fsSLO "https://get.helm.sh/helm-${V}-linux-amd64.tar.gz"
curl -fsSL "https://get.helm.sh/helm-${V}-linux-amd64.tar.gz.sha256sum" | sha256sum -c
tar -xzf "helm-${V}-linux-amd64.tar.gz"
mkdir -p ~/.local/bin
mv linux-amd64/helm ~/.local/bin/helm
rm -rf "$T"
~/.local/bin/helm version --short
