from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class IssueRequest(BaseModel):
    amount_cents: int = Field(gt=0)
    currency: str = Field(default="ZAR", min_length=3, max_length=3)
    expires_at: datetime | None = None


class AmountRequest(BaseModel):
    amount_cents: int = Field(gt=0)
    reference: str | None = Field(default=None, max_length=128)


class VoucherOut(BaseModel):
    code: str
    currency: str
    initial_amount_cents: int
    balance_cents: int
    status: str
    expires_at: datetime | None


class BalanceOut(BaseModel):
    code: str
    currency: str
    balance_cents: int
    status: str


class LedgerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entry_type: str
    amount_cents: int
    reference: str | None
    created_at: datetime
