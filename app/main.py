from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db, reporting, services
from .models import Base, LedgerEntry
from .reconcile import run_reconciliation
from .schemas import AmountRequest, BalanceOut, IssueRequest, LedgerOut, VoucherOut


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(db.engine)  # swap for Alembic migrations in production
    yield


app = FastAPI(title="Spa Voucher API", version="0.1.0", lifespan=lifespan)


def _out(v) -> dict:
    return {"code": v.code, "currency": v.currency, "initial_amount_cents": v.initial_amount_cents,
            "balance_cents": v.balance_cents, "status": services.display_status(v),
            "expires_at": v.expires_at}


def _guard(fn, *a):
    try:
        return fn(*a)
    except services.NotFound:
        raise HTTPException(404, "voucher not found")
    except services.Conflict as e:
        raise HTTPException(409, str(e))
    except services.Invalid as e:
        raise HTTPException(422, str(e))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/vouchers", response_model=VoucherOut, status_code=201)
def issue(body: IssueRequest, s: Session = Depends(db.get_session)):
    return _out(services.issue_voucher(s, body.amount_cents, body.currency, body.expires_at))


@app.get("/vouchers/{code}/balance", response_model=BalanceOut)
def balance(code: str, s: Session = Depends(db.get_session)):
    return _out(_guard(services.get_voucher, s, code))


@app.post("/vouchers/{code}/redeem", response_model=VoucherOut)
def redeem(code: str, body: AmountRequest, s: Session = Depends(db.get_session),
           idempotency_key: str | None = Header(default=None)):
    return _out(_guard(services.redeem, s, code, body.amount_cents, idempotency_key, body.reference))


@app.post("/vouchers/{code}/refund", response_model=VoucherOut)
def refund(code: str, body: AmountRequest, s: Session = Depends(db.get_session),
           idempotency_key: str | None = Header(default=None)):
    return _out(_guard(services.refund, s, code, body.amount_cents, idempotency_key, body.reference))


@app.get("/vouchers/{code}/ledger", response_model=list[LedgerOut])
def ledger(code: str, s: Session = Depends(db.get_session)):
    v = _guard(services.get_voucher, s, code)
    return s.execute(select(LedgerEntry).where(LedgerEntry.voucher_id == v.id)
                     .order_by(LedgerEntry.id)).scalars().all()


@app.post("/admin/reconcile")
def reconcile(s: Session = Depends(db.get_session)):
    r = run_reconciliation(s)
    return {"run_id": r.run_id, "vouchers_checked": r.vouchers_checked,
            "discrepancy_count": len(r.discrepancies), "discrepancies": r.discrepancies}


EntryType = Literal["ISSUE", "REDEEM", "REFUND"]


@app.get("/reports/ledger")
def report_json(entry_type: EntryType | None = None,
                date_from: datetime | None = Query(None, alias="from"),
                date_to: datetime | None = Query(None, alias="to"),
                limit: int = Query(1000, ge=1, le=10000), offset: int = Query(0, ge=0),
                s: Session = Depends(db.get_session)):
    rows = reporting.ledger_rows(s, entry_type, date_from, date_to, limit, offset)
    return {"columns": reporting.COLUMNS, "limit": limit, "offset": offset, "rows": rows}


@app.get("/reports/ledger.csv")
def report_csv(entry_type: EntryType | None = None,
               date_from: datetime | None = Query(None, alias="from"),
               date_to: datetime | None = Query(None, alias="to"),
               s: Session = Depends(db.get_session)):
    rows = reporting.ledger_rows(s, entry_type, date_from, date_to, limit=100000)
    return Response(reporting.to_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="ledger.csv"'})

STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False)
def demo():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
