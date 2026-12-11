from sqlalchemy import text

from app.models import ReconciliationRun
from app.reconcile import run_reconciliation


def test_clean_books_reconcile(session_factory, client, issue):
    v = issue(10000)
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 4000})
    s = session_factory()
    result = run_reconciliation(s)
    assert result.vouchers_checked == 1
    assert result.discrepancies == []
    assert s.query(ReconciliationRun).count() == 1


def test_detects_cached_balance_drift(engine, session_factory, client, issue):
    v = issue(10000)
    # Simulate corruption: someone edits the cached balance directly.
    with engine.begin() as conn:
        conn.execute(text("UPDATE vouchers SET balance_cents = 1 WHERE code = :c"), {"c": v["code"]})
    s = session_factory()
    result = run_reconciliation(s)
    assert len(result.discrepancies) == 1
    d = result.discrepancies[0]
    assert d["code"] == v["code"]
    assert d["cached_balance_cents"] == 1
    assert d["ledger_balance_cents"] == 10000


def test_admin_endpoint_triggers_run(client, issue):
    issue(100)
    r = client.post("/admin/reconcile")
    assert r.status_code == 200
    assert r.json()["vouchers_checked"] == 1
    assert r.json()["discrepancy_count"] == 0
