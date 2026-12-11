import pytest
from sqlalchemy import text

from app.models import LedgerEntry


def test_every_balance_change_has_a_ledger_row(client, issue):
    v = issue(10000)
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 2500, "reference": "booking-9"})
    client.post(f"/vouchers/{v['code']}/refund", json={"amount_cents": 500})
    rows = client.get(f"/vouchers/{v['code']}/ledger").json()
    assert [r["entry_type"] for r in rows] == ["ISSUE", "REDEEM", "REFUND"]
    assert [r["amount_cents"] for r in rows] == [10000, -2500, 500]
    assert sum(r["amount_cents"] for r in rows) == 8000
    assert rows[1]["reference"] == "booking-9"


def test_ledger_rows_cannot_be_updated_via_orm(session_factory, client, issue):
    issue(1000)
    s = session_factory()
    entry = s.query(LedgerEntry).first()
    entry.amount_cents = 999999
    with pytest.raises(Exception, match="append-only"):
        s.commit()


def test_ledger_rows_cannot_be_deleted_via_orm(session_factory, client, issue):
    issue(1000)
    s = session_factory()
    s.delete(s.query(LedgerEntry).first())
    with pytest.raises(Exception, match="append-only"):
        s.commit()


def test_ledger_rows_cannot_be_changed_via_raw_sql(engine, client, issue):
    issue(1000)
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE ledger_entries SET amount_cents = 5"))
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM ledger_entries"))
