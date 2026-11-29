# 0008. KServe Raw 모드 + MLflow 별칭 롤백

**상황:** 장애 감지 모델을 쿠버네티스에서 서빙하고, 새 버전 배포와 롤백을 보여줘야 한다. KServe의 Serverless 모드는 Knative와 Istio(또는 Kourier)가 필요해 kind에서 무겁다.

**결정:** **KServe RawDeployment(Standard) 모드**로 설치한다(cert-manager만 추가). 예측 서버는 직접 만든 이미지로, 시작할 때 MLflow에서 `models:/incident-detector@production`을 불러오고 응답에 모델 버전을 담는다.

**롤백:** MLflow의 `production` 별칭을 이전 버전으로 옮기고 예측 서버를 재시작한다. 코드나 이미지 배포가 필요 없다. 재시작은 `kubectl rollout restart`가 아니라 ISVC에 어노테이션을 바꾸는 방식(`deploy/kserve/restart.sh`)으로 한다. KServe 컨트롤러가 Deployment 직접 변경을 되돌리기 때문이다. (v1 ↔ v3 전환 시연 완료)

**이유**
- Raw 모드는 일반 Deployment와 Service라 가볍고 디버깅이 쉽다.
- "어떤 모델을 서빙하나"를 MLflow 별칭 하나로 관리하면, 승격과 롤백이 같은 동작(별칭 이동)이 된다.

**버린 대안**
- Serverless 모드: 카나리 트래픽 분할(`canaryTrafficPercent`)과 0으로 축소가 되지만, Knative와 Istio 운영 부담이 크다.
- KServe 내장 MLflow 런타임(MLServer): 모델을 S3나 PVC 경로(`storageUri`)로 받아야 한다. 프록시 아티팩트 구성(0007)과 맞지 않는다.

**감수한 것:** **카나리 트래픽 분할이 없다.** 대신 롤링 업데이트와 별칭 롤백으로 대응한다. 면접에서는 "kubeadm 클러스터에서는 Serverless 모드로 카나리를 붙일 수 있다"고 확장 방향을 말한다.
