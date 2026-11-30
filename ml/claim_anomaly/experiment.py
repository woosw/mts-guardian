"""로컬 실험: 파이프라인과 같은 날짜 분할로 학습·검증·시험 지표를 출력한다 (MLflow 없이).

사용: bash ml/claim_anomaly/run_tests.sh experiment
"""
import json

import pandas as pd

from claim_anomaly.dataset import split_rows
from claim_anomaly.train import fit_select, metrics, score

# 날짜 단위 분할 (같은 날 청구가 두 세트에 섞이지 않게). 시드도 세트마다 다르다.
SPLITS = {
    "train": "2026-11-02:11,2026-11-03:12,2026-11-04:13,2026-11-05:14,2026-11-06:15,2026-11-09:16",
    "val": "2026-11-10:21,2026-11-11:22",
    "test": "2026-11-12:31,2026-11-13:32",
}

if __name__ == "__main__":
    df = {k: pd.DataFrame(split_rows(v)) for k, v in SPLITS.items()}
    for k, d in df.items():
        print(k, len(d), "suspicious", int(d.suspicious.sum()), d.false_reason.value_counts().to_dict())
    name, model, val, trials = fit_select(df["train"], df["val"])
    for t in trials:
        print(json.dumps(t, ensure_ascii=False))
    t = df["test"]
    print("chosen", name)
    print("test model   ", json.dumps(metrics(t.suspicious, score(model, t))))
    print("test baseline", json.dumps(metrics(t.suspicious, t.rule_score)))
    t = t.assign(s=score(model, t))
    print(t.groupby(["truth_label", "false_reason"]).agg(n=("s", "size"), model=("s", "mean"),
                                                         rule=("rule_score", "mean")).round(3))
