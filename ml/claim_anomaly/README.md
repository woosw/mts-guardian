# claim-anomaly: 청구 이상 점수

의심 청구에 0~1 점수를 매겨 **사람이 검토할 순서**를 정합니다. 보상 금액은 계속 규칙 엔진이 기록 기준으로 정하고, 이 점수는 금액·승인 여부에 쓰지 않습니다.

## 구성
| 파일 | 내용 |
|---|---|
| `features.py` | `claim_features(claim, attempts, incidents, others)` — reconcile 결과(category, diffs) + 수량 비율·가격 차이·시각 차이·장애 밖 분·반복 청구 수 등 21개. `rule_score` = 기준선 |
| `dataset.py` | 하루치 합성 데이터 → 표. 생성기에 없는 **반복 청구(duplicate)**, **수량 부풀림 20~50배(inflated)** 를 주입. 라벨 `suspicious = truth_label == "false"` (착오는 0) |
| `train.py` | 후보(로지스틱 2개, HistGradientBoosting 4개) → 검증 PR-AUC로 선택, 지표(PR-AUC, P@20, P@50, P@10%) |
| `../pipelines/claim_anomaly.py` | KFP: make_split×3 → train_select → evaluate → register_promote (MLflow 실험 `mts-claim-anomaly`, 모델 `claim-anomaly`, alias staging/production) |
| `serving/` | KServe predictor(RawDeployment), `isvc.yaml`, `sample.json` |

날짜 분할: 학습 6일(11/02~11/09) / 검증 2일(11/10~11) / 시험 2일(11/12~13), 세트마다 시드가 다릅니다.

## 실행 (WSL)
```bash
bash ml/claim_anomaly/run_tests.sh              # 테스트 (python:3.12-slim)
bash ml/claim_anomaly/run_tests.sh experiment   # 로컬 지표
bash ml/claim_anomaly/build.sh 0.1.0            # mts-claim-ml, mts-claim-predictor
bash ml/run_in_docker.sh ml/pipelines/claim_anomaly.py --host http://127.0.0.1:8090
kubectl --context kind-mts-guardian apply -f ml/claim_anomaly/serving/isvc.yaml
```

## 정직한 한계
- 합성 데이터에서 거짓 청구 유형이 규칙처럼 깔끔해서(장애 실패 아님, 수량 20배 이상, 같은 내용 반복) 모델 점수가 거의 완벽하게 나옵니다. 실제 데이터에서는 훨씬 낮을 것입니다.
- 기준선 v2에 수량 비율 규칙(`+0.4 × min(1, |log 배수| / 3)`)을 넣었습니다. 생성기 경계(10배/20배)에 맞춘 문턱은 일부러 쓰지 않았습니다.
  시험 세트: PR-AUC 0.848 → **0.902**, 하지만 P@20 0.90 → 0.75, P@50 0.96 → 0.90, P@10% 0.98 → 0.93으로 **상위권은 나빠짐**.
  착오(수량 2~10배) 청구도 점수가 올라 상위에 섞이기 때문입니다(착오 평균 0.20 → 0.26). 모델(PR-AUC 0.9998, 상위 k 1.00)은 여전히 앞섭니다.
  KFP run `2814dfd8`(이미지 0.1.1)로 다시 돌려 MLflow 모델 v2에 새 기준선 지표를 기록했고, predictor도 v2로 재시작했습니다(같은 데이터·시드라 점수는 v1과 같음).
  (v1 = run `e0964581`, 예전 규칙 기준선 0.848)
- 착오(수량 2/5/10배)와 부풀림(20~50배)의 경계는 생성기 설정을 그대로 반영합니다.

## 백엔드 연결 제안 (backend/ 는 고치지 않음)
1. **claim 저장 시**: 기존 reconcile을 돈 직후 같은 손님의 시도·그날 장애·그 손님의 이전 청구로 `claim_features(...)`를 만들고 KServe에 보냅니다.
   `POST http://claim-anomaly-predictor.serving.svc.cluster.local/v1/models/claim-anomaly:predict` body `{"instances":[features]}`
2. **저장 필드(제안)**: `claims` 테이블에 `review_score REAL NULL`, `review_score_model TEXT NULL`(예 `claim-anomaly/1`), `review_scored_at TIMESTAMPTZ NULL`. 응답의 `model_version`을 같이 남겨 나중에 어떤 모델이 매긴 점수인지 알 수 있게 합니다.
3. **실패 시**: 타임아웃(예 300ms)·오류면 점수를 NULL로 두고 저장은 그대로 진행. 검토 큐는 `review_score DESC NULLS FIRST`(점수 없는 건은 먼저 사람이 봄).
4. **금액과 분리**: 보상 계산(rules.py)에는 점수를 넘기지 않습니다. 검토 화면 정렬과 "우선 검토" 표시에만 씁니다.
5. **코드 위치**: `features.py`는 표준 라이브러리 + `mts_guardian.compensation.reconcile`만 쓰므로 백엔드로 옮기거나 패키지로 공유할 수 있습니다. 옮길 때 `FEATURES` 순서는 모델 버전 태그 `features`와 같아야 합니다(predictor는 이름으로 받으므로 순서가 달라도 동작).
6. **Kafka 워커 방식(대안)**: 청구 저장 이벤트를 받은 워커가 점수를 매겨 나중에 채우면 저장 지연이 없습니다.
