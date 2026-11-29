#!/usr/bin/env bash
# WSL에서 실행: SSH로 3대에 노드 설정 → kubeadm init/join → Calico, MetalLB, local-path.
#   bash deploy/kubeadm/cluster-up.sh            # 전체
#   bash deploy/kubeadm/cluster-up.sh check      # SSH 연결만 확인
# kubeconfig는 ~/.kube/mts-kubeadm.conf 로 따로 저장한다 (kind 설정과 섞지 않음).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$HERE/inventory.env"
export PATH="$HOME/.local/bin:$PATH"
KCFG="$HOME/.kube/mts-kubeadm.conf"
SSH_OPTS=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8)

ALL_IPS="$CP_IP"
for w in $WORKERS; do ALL_IPS="$ALL_IPS ${w#*=}"; done

run() { ssh "${SSH_OPTS[@]}" "$SSH_USER@$1" "${@:2}"; }

echo "== SSH 확인"
for ip in $ALL_IPS; do run "$ip" 'echo "  $(hostname) $(hostname -I | awk "{print \$1}") ok"'; done
[ "${1:-}" = "check" ] && exit 0

echo "== 노드 설정 (containerd, kubeadm)"
for ip in $ALL_IPS; do
  scp "${SSH_OPTS[@]}" -q "$HERE/node-setup.sh" "$SSH_USER@$ip:/tmp/node-setup.sh"
  run "$ip" "sed -i 's/\r\$//' /tmp/node-setup.sh && sudo K8S_MINOR=$K8S_MINOR bash /tmp/node-setup.sh" | tail -1
done

echo "== kubeadm init ($CP_NAME)"
if run "$CP_IP" 'test -f /etc/kubernetes/admin.conf'; then
  echo "  이미 초기화됨, 건너뜀"
else
  run "$CP_IP" "sudo kubeadm init --apiserver-advertise-address=$CP_IP --pod-network-cidr=$POD_CIDR --node-name=$CP_NAME" | tail -3
fi
mkdir -p "$HOME/.kube"
run "$CP_IP" 'sudo cat /etc/kubernetes/admin.conf' >"$KCFG"
chmod 600 "$KCFG"
export KUBECONFIG="$KCFG"

echo "== worker join"
JOIN="$(run "$CP_IP" 'sudo kubeadm token create --print-join-command')"
for w in $WORKERS; do
  name="${w%%=*}"; ip="${w#*=}"
  if run "$ip" 'test -f /etc/kubernetes/kubelet.conf'; then echo "  $name 이미 참여"; continue; fi
  run "$ip" "sudo $JOIN --node-name=$name" | tail -1
done

echo "== Calico $CALICO_VERSION (operator)"
kubectl create -f "https://raw.githubusercontent.com/projectcalico/calico/$CALICO_VERSION/manifests/operator-crds.yaml" 2>/dev/null || true
kubectl create -f "https://raw.githubusercontent.com/projectcalico/calico/$CALICO_VERSION/manifests/tigera-operator.yaml" 2>/dev/null || true
kubectl wait --for=condition=Established crd/installations.operator.tigera.io --timeout=120s
kubectl apply -f "$HERE/calico-installation.yaml"

echo "== 노드 Ready 대기"
kubectl wait --for=condition=Ready nodes --all --timeout=600s

echo "== MetalLB $METALLB_VERSION"
kubectl apply -f "https://raw.githubusercontent.com/metallb/metallb/$METALLB_VERSION/config/manifests/metallb-native.yaml"
kubectl -n metallb-system rollout status deploy/controller --timeout=300s
kubectl -n metallb-system wait --for=condition=Ready pod -l component=controller --timeout=300s
sed "s/__RANGE__/$METALLB_RANGE/" "$HERE/metallb-pool.yaml" | kubectl apply -f -

echo "== local-path-provisioner $LOCAL_PATH_VERSION (기본 StorageClass)"
kubectl apply -f "https://raw.githubusercontent.com/rancher/local-path-provisioner/$LOCAL_PATH_VERSION/deploy/local-path-storage.yaml"
kubectl patch storageclass local-path -p '{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'

echo "== 결과"
kubectl get nodes -o wide
echo "사용: export KUBECONFIG=$KCFG   (확인: bash deploy/kubeadm/verify.sh)"
