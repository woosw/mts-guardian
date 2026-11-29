# 0009. Airflow DAG는 이미지에 포함

**상황:** Airflow 파드가 DAG 파일을 읽어야 한다. 흔한 방법은 gitSync(원격 git 저장소 동기화)나 공유 볼륨이다.

**결정:** DAG와 컴파일된 KFP 파이프라인 YAML을 **Airflow 커스텀 이미지**(`localhost:5001/mts-airflow:<날짜-시각>`)에 넣는다. 배포는 `deploy/airflow/install.sh`(빌드 → 푸시 → helm upgrade).

**이유**
- 아직 git 원격 저장소가 없어 gitSync를 쓸 수 없다.
- kind에서 호스트 폴더를 공유하려면 클러스터를 다시 만들어야 한다(extraMounts).
- 이미지 태그가 곧 DAG 버전이 되어 롤백이 쉽다(이전 태그로 helm upgrade).

**버린 대안**
- gitSync: 원격 저장소가 생기면 다시 검토.
- 공유 PVC에 DAG 복사: 버전 추적이 안 된다.

**감수한 것**
- DAG나 파이프라인을 바꿀 때마다 이미지를 다시 빌드해야 한다.
- kfp 설치가 Airflow의 의존성(opentelemetry-api, kubernetes, oauthlib) 버전을 바꿔 Airflow가 안 떴다 → Dockerfile에서 Airflow constraints 버전으로 다시 고정했다.
