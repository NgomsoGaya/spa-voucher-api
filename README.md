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

_(No entries yet. Don't ship this section empty or invented.)_

## Known limitations / next steps
- Schema is created with `create_all`; production should use Alembic migrations.
- No authentication yet (admin and report endpoints should require an API key or OAuth).
- Concurrency locking is exercised on Postgres only in principle; add a threaded
  double-spend test against Postgres.
- CSV export builds the file in memory; stream it for very large ledgers.
