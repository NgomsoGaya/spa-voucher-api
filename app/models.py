"""Data model.

Design rule: the ledger is the source of truth. `vouchers.balance_cents` is a cached
value kept in step with it inside the same transaction, and the daily reconciliation
job proves the two still agree.
"""
from datetime import datetime, timezone

from sqlalchemy import (DDL, JSON, BigInteger, CheckConstraint, DateTime, ForeignKey,
                        Integer, String, UniqueConstraint, event)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Voucher(Base):
    __tablename__ = "vouchers"
    __table_args__ = (CheckConstraint("balance_cents >= 0", name="ck_balance_non_negative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="ZAR")
    initial_amount_cents: Mapped[int] = mapped_column(BigInteger)
    balance_cents: Mapped[int] = mapped_column(BigInteger)  # cached; ledger is authoritative
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | redeemed
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    entries: Mapped[list["LedgerEntry"]] = relationship(back_populates="voucher")


class LedgerEntry(Base):
    """Append-only. Amounts are signed: ISSUE +, REDEEM -, REFUND +."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        UniqueConstraint("voucher_id", "idempotency_key", name="uq_voucher_idempotency"),
        CheckConstraint("entry_type IN ('ISSUE','REDEEM','REFUND')", name="ck_entry_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    voucher_id: Mapped[int] = mapped_column(ForeignKey("vouchers.id"), index=True)
    entry_type: Mapped[str] = mapped_column(String(8))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    voucher: Mapped[Voucher] = relationship(back_populates="entries")


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    vouchers_checked: Mapped[int] = mapped_column(Integer)
    discrepancy_count: Mapped[int] = mapped_column(Integer)
    details: Mapped[list] = mapped_column(JSON, default=list)


# --- Append-only enforcement ------------------------------------------------------
# Layer 1 (application): refuse to flush UPDATE/DELETE of ledger rows.
# Layer 2 (database): triggers, so raw SQL or other clients are blocked too.

class LedgerImmutableError(RuntimeError):
    pass


@event.listens_for(Session, "before_flush")
def _block_ledger_mutation(session, flush_context, instances):
    for obj in list(session.dirty) + list(session.deleted):
        if isinstance(obj, LedgerEntry) and (obj in session.deleted or session.is_modified(obj)):
            raise LedgerImmutableError("ledger is append-only: rows cannot be updated or deleted")


_PG_FN = DDL("""
CREATE OR REPLACE FUNCTION ledger_block_mutation() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'ledger is append-only';
END;
$$ LANGUAGE plpgsql
""")
_PG_TRG = DDL("""
CREATE TRIGGER ledger_append_only BEFORE UPDATE OR DELETE ON ledger_entries
FOR EACH ROW EXECUTE FUNCTION ledger_block_mutation()
""")
_SQLITE_UPD = DDL("""
CREATE TRIGGER ledger_no_update BEFORE UPDATE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END
""")
_SQLITE_DEL = DDL("""
CREATE TRIGGER ledger_no_delete BEFORE DELETE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END
""")

for ddl, dialect in ((_PG_FN, "postgresql"), (_PG_TRG, "postgresql"),
                     (_SQLITE_UPD, "sqlite"), (_SQLITE_DEL, "sqlite")):
    event.listen(LedgerEntry.__table__, "after_create", ddl.execute_if(dialect=dialect))
