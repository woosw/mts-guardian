# 0006. docker 그룹은 개발 한정, 클러스터 안 빌드는 Kaniko

**상황:** kind를 쓰려면 Docker 접근 권한이 필요하다. 그런데 docker 그룹은 사실상 root 권한이다(`docker run -v /:/host`로 호스트 전체 접근 가능).

**결정**
- **개인 개발 환경(WSL)**에서만 사용자를 docker 그룹에 넣는다.
- **클러스터 안 이미지 빌드**(파이프라인, 배포 작업)는 **Kaniko**로 데몬과 root 없이 빌드해 `localhost:5001`에 올린다. 원본 GoogleContainerTools/kaniko는 2025년 보관 처리되어 유지되는 포크를 쓰고, BuildKit rootless와 비교한다.
- **운영 노드(kubeadm)**는 Docker 없이 containerd를 쓴다.
- 우리 컨테이너는 non-root로 실행하고, 매니페스트에 `securityContext.runAsNonRoot`를 넣는다.

**이유:** 편의와 보안의 경계를 환경별로 나눈다. docker.sock을 파드에 마운트하는 방식은 보안 사고의 단골 원인이라 쓰지 않는다.

**버린 대안**
- Podman을 kind의 메인 엔진으로: kind의 Podman 지원이 실험 단계이고, WSL에서 rootless cgroup 설정이 자주 막힌다. 이미지 빌드 용도로는 나중에 검토.
- 공용 환경에서도 docker 그룹: 권한 상승 위험.

**감수한 것:** 개발 환경에서는 docker 그룹 권한을 그대로 쓴다. README에 개발 환경 한정임을 명시.

**갱신(2026-11-29):** Kaniko 유지 결정을 확인했다. 원본은 보관됨, Chainguard 포크는 무료 pull 불가(FORBIDDEN)라 제외, 커뮤니티 포크 `ghcr.io/osscontainertools/kaniko:v1.29.2`를 채택. ns `build`에서 privileged 없이 동작하며 빌더만 root(+최소 capability, PSA baseline)로 완화하고 결과 이미지는 non-root. BuildKit rootless는 seccomp/AppArmor Unconfined가 필요해 예비안으로 둔다. 상세는 setup.md 17절.

