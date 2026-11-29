from datetime import date, datetime

from mts_guardian.data_factory.ground_truth import generate

D = date(2026, 11, 27)


def _res():
    return generate(D, seed=7, n_customers=1500, n_incidents=3)


def test_deterministic():
    a, b = _res(), _res()
    assert [c.claimed for c in a["claims"]] == [c.claimed for c in b["claims"]]


def test_incidents_do_not_overlap():
    inc = _res()["incidents"]
    for x, y in zip(inc, inc[1:]):
        assert x.end < y.start


def test_incident_failures_are_inside_window_and_scope():
    r = _res()
    incs = {i.incident_id: i for i in r["incidents"]}
    custs = {c.customer_id: c for c in r["customers"]}
    for a in r["order_attempts"]:
        if a.incident_id:
            i, c = incs[a.incident_id], custs[a.customer_id]
            t = datetime.fromisoformat(a.ts).replace(second=0)
            assert datetime.fromisoformat(i.start) <= t < datetime.fromisoformat(i.end)
            assert i.scope_os in ("all", c.os) and i.scope_telecom in ("all", c.telecom)
            assert a.status == "failed" and a.error_code == i.error_code


def test_claim_labels_consistent_with_truth():
    r = _res()
    att = {a.attempt_id: a for a in r["order_attempts"]}
    labels = {c.truth_label for c in r["claims"]}
    assert labels == {"fact", "misremember", "false"}
    for c in r["claims"]:
        if c.truth_label == "fact":
            a = att[c.truth_attempt_id]
            assert a.incident_id and c.claimed["qty"] == a.qty and c.claimed["symbol"] == a.symbol
        elif c.truth_label == "misremember":
            assert c.diffs and att[c.truth_attempt_id].incident_id
        else:
            assert c.false_reason and c.truth_incident_id is None


def test_non_fact_ratio_reasonable():
    cl = _res()["claims"]
    ratio = sum(c.truth_label != "fact" for c in cl) / len(cl)
    assert 0.15 <= ratio <= 0.35


def test_fake_accounts_only():
    assert all(c.account_no.startswith("999-") for c in _res()["customers"])
