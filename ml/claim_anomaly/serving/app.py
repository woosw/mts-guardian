"""KServe predictor: MLflow `claim-anomaly@production` 을 로드해 V1 :predict 로 청구 이상 점수를 돌려준다.

- 입력 순서(FEATURES)는 모델 버전 태그 `features` 에서 읽는다 (학습 코드와 항상 같게).
- 요청: {"instances": [{"cat_incident_failure": 1, ..., "submit_delay_min": 55.0}]}  (claim_features 결과 그대로)
- 응답: {"predictions": [{"anomaly_score": 0.97}], "model_name", "model_version", "model_uri"}
- 점수는 검토 순서에만 쓴다. 보상 금액에는 쓰지 않는다.
"""
import logging
import os
from typing import Dict

import mlflow
import mlflow.sklearn
import pandas as pd
from kserve import Model, ModelServer
from kserve.errors import InvalidInput
from mlflow import MlflowClient

logger = logging.getLogger("claim-anomaly")
MODEL_NAME = os.environ.get("REGISTERED_MODEL", "claim-anomaly")
MODEL_ALIAS = os.environ.get("MODEL_ALIAS", "production")


class ClaimAnomaly(Model):
    def __init__(self, name: str):
        super().__init__(name)
        self.model_uri = f"models:/{MODEL_NAME}@{MODEL_ALIAS}"
        self.load()

    def load(self) -> bool:
        mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow.mlflow.svc.cluster.local:5000"))
        mv = MlflowClient().get_model_version_by_alias(MODEL_NAME, MODEL_ALIAS)
        self.model_version = str(mv.version)
        self.features = mv.tags["features"].split(",")
        self.model = mlflow.sklearn.load_model(self.model_uri)
        logger.info("loaded %s -> version %s (%d features)", self.model_uri, self.model_version, len(self.features))
        self.ready = True
        return True

    async def predict(self, payload: Dict, headers: Dict[str, str] = None,
                      response_headers: Dict[str, str] = None) -> Dict:
        inst = payload.get("instances") if isinstance(payload, dict) else None
        if not inst or not all(isinstance(i, dict) for i in inst):
            raise InvalidInput('body must be {"instances": [{feature: value, ...}]}')
        missing = sorted({f for i in inst for f in self.features if f not in i})
        if missing:
            raise InvalidInput(f"missing features {missing}")
        x = pd.DataFrame([[float(i[f]) for f in self.features] for i in inst], columns=self.features)
        p = self.model.predict_proba(x)[:, 1]
        return {"predictions": [{"anomaly_score": round(float(s), 4)} for s in p],
                "model_name": MODEL_NAME, "model_version": self.model_version, "model_uri": self.model_uri}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ModelServer().start([ClaimAnomaly(os.environ.get("MODEL_SERVE_NAME", "claim-anomaly"))])
