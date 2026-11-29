# 0001. 개발은 kind, 배포는 Hyper-V kubeadm

**상황:** 1인 개발. PC는 Hyper-V VM(8코어, 64GB) 위 Windows 11, WSL2 Ubuntu 사용. 쿠버네티스 멀티 노드 경험과 빠른 개발 반복이 둘 다 필요.

**결정:** 개발·실험은 WSL2 위 **kind**(control-plane 1 + worker 2). 배포 시연은 **Hyper-V VM 3대 + kubeadm** 클러스터에 같은 Helm 차트를 값 파일만 바꿔 올린다.

**이유**
- kind는 노드를 컨테이너로 띄워 1분 안에 다시 만들 수 있다. Kubeflow처럼 설치가 무거운 걸 실험하기 좋다.
- kubeadm은 실제 클러스터 구축 경험(containerd, CNI, 인증서)을 보여준다.

**버린 대안**
- WSL에서 kubeadm: WSL2 NAT IP가 재부팅마다 바뀌어 인증서·API 주소가 깨지고, 단일 노드만 가능.
- WSL 배포판 여러 개로 멀티 노드: 모든 배포판이 같은 VM·커널·IP를 공유해 노드가 될 수 없다.
- k3s: 가볍지만 이력서 가치가 kubeadm보다 낮다.

**감수한 것:** 환경이 둘이라 차이를 관리해야 한다 → 값 파일(`values-kind.yaml`, `values-kubeadm.yaml`)로 분리.
