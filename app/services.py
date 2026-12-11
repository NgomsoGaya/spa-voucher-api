import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import LedgerEntry, Voucher

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


class NotFound(Exception): ...
class Conflict(Exception): ...
class Invalid(Exception): ...


def _new_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def is_expired(v: Voucher) -> bool:
    exp = _aware(v.expires_at)
    return exp is not None and exp <= datetime.now(timezone.utc)


def display_status(v: Voucher) -> str:
    if v.status == "redeemed":
        return "redeemed"
    return "expired" if is_expired(v) else "active"


def get_voucher(s: Session, code: str, lock: bool = False) -> Voucher:
    stmt = select(Voucher).where(Voucher.code == code)
    if lock:
        stmt = stmt.with_for_update()  # row lock on Postgres; no-op on SQLite
    v = s.execute(stmt).scalar_one_or_none()
    if v is None:
        raise NotFound(code)
    return v


def issue_voucher(s: Session, amount_cents: int, currency: str, expires_at) -> Voucher:
    for _ in range(5):  # retry on the (astronomically unlikely) code collision
        v = Voucher(code=_new_code(), currency=currency.upper(), initial_amount_cents=amount_cents,
                    balance_cents=amount_cents, expires_at=expires_at)
        s.add(v)
        try:
            s.flush()
        except IntegrityError:
            s.rollback()
            continue
        s.add(LedgerEntry(voucher_id=v.id, entry_type="ISSUE", amount_cents=amount_cents))
        s.commit()
        return v
    raise RuntimeError("could not generate a unique voucher code")


def _replay(s: Session, v: Voucher, key: str | None, entry_type: str, amount: int):
    """Return the voucher if this idempotency key was already used identically."""
    if not key:
        return None
    prior = s.execute(select(LedgerEntry).where(
        LedgerEntry.voucher_id == v.id, LedgerEntry.idempotency_key == key)).scalar_one_or_none()
    if prior is None:
        return None
    if prior.entry_type != entry_type or abs(prior.amount_cents) != amount:
        raise Invalid("Idempotency-Key was already used with a different request")
    return v


def redeem(s: Session, code: str, amount: int, key: str | None, reference: str | None) -> Voucher:
    v = get_voucher(s, code, lock=True)
    replay = _replay(s, v, key, "REDEEM", amount)
    if replay:
        return replay
    if is_expired(v):
        raise Conflict("voucher has expired")
    if v.balance_cents < amount:
        raise Conflict("insufficient balance")
    v.balance_cents -= amount
    if v.balance_cents == 0:
        v.status = "redeemed"
    s.add(LedgerEntry(voucher_id=v.id, entry_type="REDEEM", amount_cents=-amount,
                      idempotency_key=key, reference=reference))
    s.commit()
    return v


def refund(s: Session, code: str, amount: int, key: str | None, reference: str | None) -> Voucher:
    v = get_voucher(s, code, lock=True)
    replay = _replay(s, v, key, "REFUND", amount)
    if replay:
        return replay
    net_spent = -(s.execute(select(func.coalesce(func.sum(LedgerEntry.amount_cents), 0)).where(
        LedgerEntry.voucher_id == v.id, LedgerEntry.entry_type.in_(("REDEEM", "REFUND")))).scalar_one())
    if amount > net_spent:
        raise Conflict("refund exceeds amount redeemed")
    v.balance_cents += amount
    v.status = "active"
    s.add(LedgerEntry(voucher_id=v.id, entry_type="REFUND", amount_cents=amount,
                      idempotency_key=key, reference=reference))
    s.commit()
    return v
