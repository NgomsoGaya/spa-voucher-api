from datetime import datetime, timedelta, timezone


def test_issue_creates_voucher_with_full_balance(client):
    r = client.post("/vouchers", json={"amount_cents": 15000, "currency": "ZAR"})
    assert r.status_code == 201
    body = r.json()
    assert body["balance_cents"] == 15000
    assert body["status"] == "active"
    assert len(body["code"]) >= 10


def test_issue_rejects_non_positive_amount(client):
    assert client.post("/vouchers", json={"amount_cents": 0}).status_code == 422
    assert client.post("/vouchers", json={"amount_cents": -5}).status_code == 422


def test_balance_endpoint(client, issue):
    v = issue(5000)
    r = client.get(f"/vouchers/{v['code']}/balance")
    assert r.status_code == 200
    assert r.json()["balance_cents"] == 5000


def test_unknown_code_is_404(client):
    assert client.get("/vouchers/NOPE/balance").status_code == 404
    assert client.post("/vouchers/NOPE/redeem", json={"amount_cents": 1}).status_code == 404


def test_partial_redeem_reduces_balance(client, issue):
    v = issue(10000)
    r = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 3000})
    assert r.status_code == 200
    assert r.json()["balance_cents"] == 7000


def test_full_redeem_marks_redeemed(client, issue):
    v = issue(10000)
    r = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 10000})
    assert r.json()["balance_cents"] == 0
    assert r.json()["status"] == "redeemed"


def test_cannot_overspend(client, issue):
    v = issue(1000)
    r = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 1001})
    assert r.status_code == 409
    assert client.get(f"/vouchers/{v['code']}/balance").json()["balance_cents"] == 1000


def test_cannot_redeem_expired(client, issue):
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    v = issue(1000, expires_at=past)
    r = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 100})
    assert r.status_code == 409


def test_redeem_is_idempotent_with_key(client, issue):
    v = issue(10000)
    h = {"Idempotency-Key": "booking-123"}
    a = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 4000}, headers=h)
    b = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 4000}, headers=h)
    assert a.status_code == b.status_code == 200
    assert b.json()["balance_cents"] == 6000  # charged once only


def test_idempotency_key_reuse_with_different_amount_is_rejected(client, issue):
    v = issue(10000)
    h = {"Idempotency-Key": "k1"}
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 1000}, headers=h)
    r = client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 2000}, headers=h)
    assert r.status_code == 422


def test_refund_restores_balance(client, issue):
    v = issue(10000)
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 6000})
    r = client.post(f"/vouchers/{v['code']}/refund", json={"amount_cents": 2000})
    assert r.status_code == 200
    assert r.json()["balance_cents"] == 6000


def test_refund_cannot_exceed_net_redeemed(client, issue):
    v = issue(10000)
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 1000})
    r = client.post(f"/vouchers/{v['code']}/refund", json={"amount_cents": 1001})
    assert r.status_code == 409


def test_refund_on_fully_redeemed_reactivates(client, issue):
    v = issue(1000)
    client.post(f"/vouchers/{v['code']}/redeem", json={"amount_cents": 1000})
    r = client.post(f"/vouchers/{v['code']}/refund", json={"amount_cents": 1000})
    assert r.json()["status"] == "active"
