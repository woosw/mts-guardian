"""시험일 청구 두 건(진짜 1, 부풀림 1)의 입력값으로 sample.json 을 만든다."""
import json
from pathlib import Path

from claim_anomaly.dataset import day_rows
from claim_anomaly.features import FEATURES

rows = day_rows("2026-11-12", 31)
pick = [next(r for r in rows if r["false_reason"] == k) for k in ("", "inflated")]
out = Path(__file__).with_name("sample.json")
out.write_text(json.dumps({"instances": [{k: r[k] for k in FEATURES} for r in pick]}, indent=1))
print([(r["claim_id"], r["truth_label"], r["false_reason"], r["rule_score"]) for r in pick])
