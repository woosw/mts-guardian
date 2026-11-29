"""KServe 커스텀 predictor: MLflow 레지스트리의 `incident-detector@production` 을 로드해 V1 :predict 로 서빙.

- 시작(load)할 때 MLFLOW_TRACKING_URI 로 모델 레지스트리에 접속해 alias 를 버전 번호로 풀고, 모델을 HTTP(프록시 아티팩트)로 받는다.
- 입력 특성 순서는 학습 파이프라인(ml/pipelines/demo_detection.py)과 같다: requests, error_rate, p95_ms.
- 요청: {"instances": [[1000, 0.01, 250], {"requests": 400, "error_rate": 0.3, "p95_ms": 1800}]}  (리스트/딕셔너리 혼용 가능)
- 응답: {"predictions": [{"anomaly_score": ..., "is_incident": ...}], "model_name", "model_version", "model_uri"}
"""
import logging
import os
from typing import Any, Dict, Optional

import mlflow
import mlflow.sklearn
import numpy as np
from kserve import Model, ModelServer
from kserve.errors import InvalidInput
from mlflow import MlflowClient

logger = logging.getLogger("mts-detector")

FEATURES = ["requests", "error_rate", "p95_ms"]  # demo_detection.py 의 X 컬럼 순서와 동일해야 한다
MODEL_NAME = os.environ.get("REGISTERED_MODEL", "incident-detector")
MODEL_ALIAS = os.environ.get("MODEL_ALIAS", "production")


class IncidentDetector(Model):
    def __init__(self, name: str):
        super().__init__(name)
        self.model = None
        self.model_version: Optional[str] = None
        self.model_uri = f"models:/{MODEL_NAME}@{MODEL_ALIAS}"
        self.load()

    def load(self) -> bool:
        uri = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow.mlflow.svc.cluster.local:5000")
        mlflow.set_tracking_uri(uri)
        mv = MlflowClient().get_model_version_by_alias(MODEL_NAME, MODEL_ALIAS)
        self.model_version = str(mv.version)
        # sklearn flavor 로 로드해야 score_samples(이상 점수)를 쓸 수 있다 (pyfunc 은 predict 만 노출)
        self.model = mlflow.sklearn.load_model(self.model_uri)
        logger.info("loaded %s -> version %s (run %s) from %s", self.model_uri, self.model_version, mv.run_id, uri)
        self.ready = True
        return self.ready

    @staticmethod
    def _row(inst: Any) -> list:
        if isinstance(inst, dict):
            missing = [f for f in FEATURES if f not in inst]
            if missing:
                raise InvalidInput(f"missing features {missing}; expected {FEATURES}")
            return [float(inst[f]) for f in FEATURES]
        if isinstance(inst, (list, tuple)) and len(inst) == len(FEATURES):
            return [float(v) for v in inst]
        raise InvalidInput(f"each instance must be {FEATURES} as a list or an object")

    async def predict(self, payload: Dict, headers: Dict[str, str] = None, response_headers: Dict[str, str] = None) -> Dict:
        instances = payload.get("instances") if isinstance(payload, dict) else None
        if not instances:
            raise InvalidInput('body must be {"instances": [...]}')
        x = np.array([self._row(i) for i in instances])
        # IsolationForest: predict -1 = 이상, score_samples 는 낮을수록 이상 (여기서는 부호를 뒤집어 클수록 이상)
        is_incident = self.model.predict(x) == -1
        score = -self.model.score_samples(x)
        return {
            "predictions": [
                {"anomaly_score": round(float(s), 4), "is_incident": bool(b)} for s, b in zip(score, is_incident)
            ],
            "model_name": MODEL_NAME,
            "model_version": self.model_version,
            "model_uri": self.model_uri,
        }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    # --model_name 등 kserve 기본 인자는 ModelServer 가 파싱한다 (ISVC args 로 전달)
    name = os.environ.get("MODEL_SERVE_NAME", "incident-detector")
    ModelServer().start([IncidentDetector(name)])
