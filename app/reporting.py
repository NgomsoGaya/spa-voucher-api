"""BI-shaped reporting. One flat row per ledger entry, with a running balance.

The running balance is computed in a subquery *before* filters are applied, so
filtering by date or type never changes `balance_after_cents`.
"""
import csv
import io
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import LedgerEntry, Voucher

COLUMNS = ["ledger_id", "voucher_code", "entry_type", "amount_cents",
           "balance_after_cents", "currency", "reference", "created_at"]


def ledger_rows(s: Session, entry_type: str | None = None, date_from: datetime | None = None,
                date_to: datetime | None = None, limit: int = 1000, offset: int = 0) -> list[dict]:
    inner = (
        select(
            LedgerEntry.id.label("ledger_id"),
            Voucher.code.label("voucher_code"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount_cents.label("amount_cents"),
            func.sum(LedgerEntry.amount_cents).over(
                partition_by=LedgerEntry.voucher_id, order_by=LedgerEntry.id
            ).label("balance_after_cents"),
            Voucher.currency.label("currency"),
            LedgerEntry.reference.label("reference"),
            LedgerEntry.created_at.label("created_at"),
        ).join(Voucher, Voucher.id == LedgerEntry.voucher_id).subquery()
    )
    stmt = select(inner)
    if entry_type:
        stmt = stmt.where(inner.c.entry_type == entry_type)
    if date_from:
        stmt = stmt.where(inner.c.created_at >= date_from)
    if date_to:
        stmt = stmt.where(inner.c.created_at < date_to)
    stmt = stmt.order_by(inner.c.ledger_id).limit(limit).offset(offset)
    out = []
    for r in s.execute(stmt).mappings():
        row = dict(r)
        row["balance_after_cents"] = int(row["balance_after_cents"])
        row["created_at"] = row["created_at"].isoformat()
        out.append(row)
    return out


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
