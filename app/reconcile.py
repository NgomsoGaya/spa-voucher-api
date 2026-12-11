"""Daily reconciliation: does every voucher's cached balance equal the sum of its ledger?

Run:  python -m app.reconcile      (exit code 1 if any discrepancy, so cron/alerting can act)
"""
import sys
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import LedgerEntry, ReconciliationRun, Voucher


@dataclass
class ReconciliationResult:
    run_id: int
    vouchers_checked: int
    discrepancies: list[dict]


def run_reconciliation(s: Session) -> ReconciliationResult:
    ledger_sum = func.coalesce(func.sum(LedgerEntry.amount_cents), 0)
    rows = s.execute(
        select(Voucher.code, Voucher.balance_cents, ledger_sum)
        .outerjoin(LedgerEntry, LedgerEntry.voucher_id == Voucher.id)
        .group_by(Voucher.id, Voucher.code, Voucher.balance_cents)
    ).all()
    discrepancies = [
        {"code": code, "cached_balance_cents": cached, "ledger_balance_cents": int(ledger),
         "difference_cents": cached - int(ledger)}
        for code, cached, ledger in rows if cached != int(ledger)
    ]
    run = ReconciliationRun(vouchers_checked=len(rows), discrepancy_count=len(discrepancies),
                            details=discrepancies)
    s.add(run)
    s.commit()
    return ReconciliationResult(run.id, len(rows), discrepancies)


def main() -> int:
    from .db import SessionLocal
    with SessionLocal() as s:
        result = run_reconciliation(s)
    print(f"checked={result.vouchers_checked} discrepancies={len(result.discrepancies)}")
    for d in result.discrepancies:
        print("  MISMATCH", d)
    return 1 if result.discrepancies else 0


if __name__ == "__main__":
    sys.exit(main())
