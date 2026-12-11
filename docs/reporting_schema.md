# Reporting schema

Grain: **one row per ledger entry.** Source: `GET /reports/ledger` (JSON, paginated) and
`GET /reports/ledger.csv` (full export). Both accept `entry_type`, `from`, `to` (ISO 8601,
`from` inclusive, `to` exclusive). The JSON endpoint also takes `limit` (max 10000) and `offset`.

| Column | Type | Description |
|---|---|---|
| `ledger_id` | integer | Unique, monotonically increasing. Use as the incremental-load watermark. |
| `voucher_code` | string | Business key of the voucher. |
| `entry_type` | `ISSUE` \| `REDEEM` \| `REFUND` | What happened. |
| `amount_cents` | integer | Signed: ISSUE +, REDEEM −, REFUND +. Divide by 100 for currency units. |
| `balance_after_cents` | integer | Voucher balance immediately after this entry. Computed over the whole voucher history, so it is unaffected by report filters. |
| `currency` | string | ISO 4217 code. Do not sum across currencies. |
| `reference` | string \| null | Caller-supplied id (e.g. booking number). |
| `created_at` | ISO 8601 UTC | Entry time. |

## Handy BI measures
- **Liability outstanding** = latest `balance_after_cents` per voucher, summed per currency.
- **Breakage** = balance on vouchers past expiry (join expiry from the API if needed).
- **Redemption rate** = −SUM(`amount_cents`) of REDEEM ÷ SUM of ISSUE, net of REFUND.

## Stability
Columns are only ever appended, never renamed or retyped, so BI models don't break.
