"""청구 데이터 수집: S3 inbox/*.jsonl → SQS → 검증 → validated/ · quarantine/.

검증 규칙은 데이터 공장 청구 형식(claim_id, customer_id, submitted_at, claimed{symbol, side, qty, price?}).
실패한 SQS 메시지만 다시 받도록 부분 배치 실패를 돌려준다 (5번 실패 시 DLQ).
의존성: 표준 라이브러리 + boto3.
"""
import json
import urllib.parse
from datetime import datetime

import boto3

s3 = boto3.client("s3")


def validate(row: dict) -> list[str]:
    errs = []
    for k in ("claim_id", "customer_id", "submitted_at"):
        if not isinstance(row.get(k), str) or not row[k]:
            errs.append(f"{k}: 필수 문자열")
    try:
        datetime.fromisoformat(str(row.get("submitted_at", "")))
    except ValueError:
        errs.append("submitted_at: ISO 시각 아님")
    c = row.get("claimed")
    if not isinstance(c, dict):
        return errs + ["claimed: 객체 아님"]
    for k in ("symbol", "side"):
        if not isinstance(c.get(k), str) or not c[k]:
            errs.append(f"claimed.{k}: 필수 문자열")
    qty = c.get("qty")
    if not isinstance(qty, (int, float)) or isinstance(qty, bool) or qty <= 0:
        errs.append("claimed.qty: 양수 아님")
    price = c.get("price")  # 시장가 청구는 가격 없음(None) 허용
    if price is not None and (not isinstance(price, (int, float)) or price <= 0):
        errs.append("claimed.price: 양수 또는 null")
    return errs


def process_object(bucket: str, key: str) -> dict:
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
    ok, bad = [], []
    for n, line in enumerate(body.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errs = validate(row) if isinstance(row, dict) else ["행이 객체 아님"]
        except json.JSONDecodeError as e:
            row, errs = line, [f"JSON 오류: {e.msg}"]
        if errs:
            bad.append({"line": n, "errors": errs, "row": row})
        else:
            ok.append(row)

    rest = key.removeprefix("inbox/")
    if ok:
        s3.put_object(Bucket=bucket, Key=f"validated/{rest}",
                      Body="\n".join(json.dumps(r, ensure_ascii=False) for r in ok).encode())
    if bad:
        s3.put_object(Bucket=bucket, Key=f"quarantine/{rest}.errors.jsonl",
                      Body="\n".join(json.dumps(b, ensure_ascii=False) for b in bad).encode())
    return {"key": key, "valid": len(ok), "invalid": len(bad)}


def handler(event, context):
    failures = []
    for rec in event.get("Records", []):
        try:
            msg = json.loads(rec["body"])
            for s3rec in msg.get("Records", []):  # s3:TestEvent 는 Records 없음 → 무시
                b = s3rec["s3"]["bucket"]["name"]
                k = urllib.parse.unquote_plus(s3rec["s3"]["object"]["key"])
                print(json.dumps(process_object(b, k), ensure_ascii=False))
        except Exception as e:
            print(json.dumps({"error": repr(e), "messageId": rec.get("messageId")}))
            failures.append({"itemIdentifier": rec["messageId"]})
    return {"batchItemFailures": failures}
