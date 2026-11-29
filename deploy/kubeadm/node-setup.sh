#!/usr/bin/env bash
# 각 노드(VM) 안에서 sudo로 실행: containerd + kubeadm/kubelet/kubectl 설치.
#   sudo K8S_MINOR=v1.35 bash node-setup.sh
# 여러 번 실행해도 안전하다.
set -euo pipefail
K8S_MINOR="${K8S_MINOR:-v1.35}"

# 1) 스왑 끄기 (kubelet 기본 요구)
swapoff -a
sed -i '/\sswap\s/ s/^#*/#/' /etc/fstab

# 2) 커널 모듈·네트워크 설정
cat >/etc/modules-load.d/k8s.conf <<'EOF'
overlay
br_netfilter
EOF
modprobe overlay
modprobe br_netfilter
cat >/etc/sysctl.d/99-k8s.conf <<'EOF'
net.bridge.bridge-nf-call-iptables  = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward                 = 1
EOF
sysctl --system >/dev/null

# 3) containerd (Ubuntu 패키지) + systemd cgroup
apt-get update -q
apt-get install -y -q containerd apt-transport-https ca-certificates curl gpg
mkdir -p /etc/containerd
containerd config default >/etc/containerd/config.toml
# containerd 1.x(`SystemdCgroup = false`)와 2.x 설정 모두 처리
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' /etc/containerd/config.toml
if ! grep -q 'SystemdCgroup = true' /etc/containerd/config.toml; then
  echo "경고: SystemdCgroup 설정을 찾지 못함. /etc/containerd/config.toml 확인 필요" >&2
fi
systemctl restart containerd
systemctl enable containerd >/dev/null

# 4) kubeadm·kubelet·kubectl (공식 pkgs.k8s.io 저장소)
mkdir -p /etc/apt/keyrings
curl -fsSL "https://pkgs.k8s.io/core:/stable:/${K8S_MINOR}/deb/Release.key" \
  | gpg --dearmor --yes -o /etc/apt/keyrings/kubernetes-apt-keyring.gpg
echo "deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] https://pkgs.k8s.io/core:/stable:/${K8S_MINOR}/deb/ /" \
  >/etc/apt/sources.list.d/kubernetes.list
apt-get update -q
apt-get install -y -q kubelet kubeadm kubectl
apt-mark hold kubelet kubeadm kubectl >/dev/null
systemctl enable kubelet >/dev/null

echo "OK $(hostname): $(containerd --version | awk '{print $3}'), $(kubeadm version -o short)"
