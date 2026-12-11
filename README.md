# Spa Voucher API

REST service to issue, redeem, refund and check balances on spa gift vouchers.
Python · FastAPI · PostgreSQL · pytest · Docker · GitHub Actions.

## Why it's built this way
- **Append-only ledger.** Every balance change is a row in `ledger_entries`. Rows can't be
  updated or deleted: blocked in the ORM *and* by a database trigger, so raw SQL is stopped too.
- **Cached balance + reconciliation.** `vouchers.balance_cents` is a cache updated in the same
  transaction as the ledger row. A daily job proves cache == ledger sum and records each run.
- **Integer cents** everywhere; no floats near money.
- **Idempotency.** Send `Idempotency-Key` on redeem/refund; retries won't double-charge, and
  reusing a key with a different amount is rejected (422).
- **Row locking.** Redeem/refund use `SELECT … FOR UPDATE` so concurrent requests can't overspend.

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| POST | `/vouchers` | Issue (`amount_cents`, `currency`, optional `expires_at`) |
| GET | `/vouchers/{code}/balance` | Balance and status |
| POST | `/vouchers/{code}/redeem` | Spend (`amount_cents`, optional `reference`) |
| POST | `/vouchers/{code}/refund` | Return spend (cannot exceed net redeemed) |
| GET | `/vouchers/{code}/ledger` | Full audit trail for one voucher |
| POST | `/admin/reconcile` | Run reconciliation now |
| GET | `/reports/ledger`, `/reports/ledger.csv` | BI export, see [docs/reporting_schema.md](docs/reporting_schema.md) |

Interactive docs at `/docs` once running.

## Run
```bash
docker compose up --build        # API on :8000, Postgres, daily reconciler
pip install -r requirements-dev.txt
pytest                           # SQLite, fast
TEST_DATABASE_URL=postgresql+psycopg://spa:spa@localhost:5432/spa_test pytest   # real Postgres
python -m app.reconcile          # run the reconciliation job by hand
```

After startup, open the interactive recruiter demo at http://localhost:8000/. Swagger documentation is at http://localhost:8000/docs.

## Development approach
Tests were written first (see the commit history: failing tests, then implementation, per slice).
CI runs the suite on SQLite and on real Postgres for every push.

## Built with AI assistance: what it got wrong, and how I fixed it
> Fill this with *real* entries as you review the code. Specific beats generic. Template:
>
> **1. What the AI produced** → **why it was wrong** → **how I found it** → **the fix / test that now guards it**

## Built with AI assistance: what it got wrong, and how I corrected it

I built this with an AI assistant, reviewing and testing its output myself. These are the real mistakes I found.

| # | Issue | Found by | Status |
|---|-------|----------|--------|
| 1 | Cents exposed as the public API contract | Using the API by hand | Open(Fix planned) |
| 2 | Refund limit enforced per voucher, not per redemption | Noticing refunds kept succeeding with new idempotency keys | Open (fix planned) |

---

### 1. Cents exposed as the public API contract

**What the AI produced:** an API that accepted and returned `amount_cents` integers.

**Why it was wrong:** integer cents is the right way to *store* money, but the people using this (reception, finance) think in rands. A price of `150.50` had to be hand-converted to `15050`, which makes it easy to issue a voucher for 100× the intended value. The AI chose the engineering-safe option without checking what the users needed.

**How I found it:** using the API manually.

**Fix :**
- Write failing tests first (`tests/test_rands.py`).
- Add a boundary layer (`app/money.py`). The API will now take and return rands as two-decimal strings (`"150.50"`) and reject a third decimal place instead of rounding.
- Storage stays integer cents, so no floats near money.

**Guarded by:** `tests/test_rands.py` (decimals, rejection of `10.005`, no float drift).

---

### 2. Refund limit enforced per voucher, not per redemption

**What I observed:** refunds kept succeeding with each new `Idempotency-Key`, and the balance kept rising.

**What was actually happening:** the balance does *not* rise without limit. A voucher-level cap stops total refunds at the total redeemed. But the cap is per voucher, not per booking. Example:

1. Issue R100. Redeem R30 for booking A and R30 for booking B (balance R40).
2. Refund R30 for booking A, then again with a different key, then again.
3. The first two succeed (balance back to R100). R60 was refunded against a R30 booking, using booking B's money.

**Root cause:** the AI treated two different problems as one.
- *Idempotency* protects against **retries of the same request**.
- *Refund limits* must protect against **different requests reversing the same booking**.
A new idempotency key is, by design, a new request, so it can never catch this.

**Why the tests missed it:** the AI's refund tests used one redemption per voucher, so "total cap" and "per-booking cap" behaved identically. The test named `refund_cannot_exceed_net_redeemed` checked the wrong invariant.

**Proposed fix:**
1. **Schema:** add nullable `reverses_entry_id` (FK to `ledger_entries.id`) on the ledger. Append-only is preserved because it's set at insert time. Add a CHECK that every new `REFUND` has it set.
2. **API:** `POST /vouchers/{code}/redeem` returns the redemption's `ledger_id`. `POST /vouchers/{code}/refund` requires `redemption_id`.
3. **Rule:** a refund is allowed only if `amount ≤ redeemed amount − sum of existing refunds with that reverses_entry_id`. Validate that the target entry is a `REDEEM` belonging to the same voucher, else 404/409. The existing voucher row lock keeps this safe under concurrency.
4. **Keep** the voucher-level cap as a second line of defence.
5. **Reporting:** append a `reverses_ledger_id` column (existing columns unchanged).
6. **Legacy data:** older refunds without a link are left as-is, nullable and excluded from the new check, via a migration.

**Regression tests to write first:**
- Two redemptions; refunding booking A twice with different keys → second is `409`.
- Partial refunds on one redemption that sum to exactly its amount succeed; one cent more is rejected.
- Refund pointing at another voucher's redemption, or at a non-`REDEEM` entry → rejected.
- Retrying the *same* refund with the *same* key is still a harmless replay.

**Status:** open.

## Known limitations / next steps
- Schema is created with `create_all`; production should use Alembic migrations.
- No authentication yet (admin and report endpoints should require an API key or OAuth).
- Concurrency locking is exercised on Postgres only in principle; add a threaded
  double-spend test against Postgres.
- CSV export builds the file in memory; stream it for very large ledgers.
