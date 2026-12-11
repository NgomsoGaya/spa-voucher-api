import csv
import io


def _seed(client, issue):
    v = issue(10000, currency="ZAR")
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 3000})
    client.post(f"/vouchers/{v['code']}/refund", json={"amount_cents": 1000})
    return v


def test_query_endpoint_returns_flat_rows_with_running_balance(client, issue):
    v = _seed(client, issue)
    rows = client.get("/reports/ledger").json()["rows"]
    assert [r["entry_type"] for r in rows] == ["ISSUE", "REDEEM", "REFUND"]
    assert [r["balance_after_cents"] for r in rows] == [10000, 7000, 8000]
    assert rows[0]["voucher_code"] == v["code"]
    assert rows[0]["currency"] == "ZAR"


def test_query_filters_by_entry_type_and_paginates(client, issue):
    _seed(client, issue)
    assert len(client.get("/reports/ledger?entry_type=REDEEM").json()["rows"]) == 1
    page = client.get("/reports/ledger?limit=2&offset=1").json()
    assert [r["entry_type"] for r in page["rows"]] == ["REDEEM", "REFUND"]


def test_csv_export_matches_documented_columns(client, issue):
    _seed(client, issue)
    r = client.get("/reports/ledger.csv")
    assert r.headers["content-type"].startswith("text/csv")
    reader = csv.DictReader(io.StringIO(r.text))
    assert reader.fieldnames == [
        "ledger_id", "voucher_code", "entry_type", "amount_cents",
        "balance_after_cents", "currency", "reference", "created_at",
    ]
    assert len(list(reader)) == 3
