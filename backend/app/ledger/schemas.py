import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.decimals import Amount, Dec

Currency = Literal["MXN", "USD"]
CapturedType = Literal[
    "OPENING", "BUY", "SELL", "DIVIDEND", "FEE", "TAX", "DEPOSIT", "WITHDRAWAL", "FX_CONVERSION", "SPLIT",
    "PLACEMENT", "INTEREST", "REDEMPTION",
]
TransactionType = CapturedType | Literal["REVERSAL"]
Market = Literal["SIC", "BMV", "US"]


def unique_ids(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(ids)) < len(ids):
        raise ValueError("Hay una evidencia repetida")
    return ids


class AccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_code: Annotated[str, StringConstraints(max_length=40)]
    alias: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    last4: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")] | None = None


class AccountOut(BaseModel):
    id: uuid.UUID
    institution_code: str
    alias: str
    masked_number: str | None
    reconciliation_status: str


class TransactionInput(BaseModel):
    """Captura de un movimiento. Qué campos exige cada tipo se define en legs.py."""

    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    type: CapturedType
    trade_date: date
    settlement_date: date | None = None
    listing_id: uuid.UUID | None = None
    quantity: Dec | None = None
    unit_price: Dec | None = None
    currency: Currency | None = None
    amount: Amount | None = None
    fee: Amount | None = None
    vat: Amount | None = None
    withholding: Amount | None = None
    opening_cost: Dec | None = None
    fx_to_base: Dec | None = None
    fx_date: date | None = None
    fx_source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    to_currency: Currency | None = None
    to_amount: Amount | None = None
    split_from: Dec | None = None
    split_to: Dec | None = None
    contract_id: uuid.UUID | None = None
    principal: Amount | None = None
    interest: Amount | None = None
    scheduled_date: date | None = None
    order_id: uuid.UUID | None = None
    evidence_ids: Annotated[list[uuid.UUID], Field(max_length=10), AfterValidator(unique_ids)] | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class CorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    replacement: TransactionInput | None = None


class ConfirmInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accept_duplicates: bool = False


class DraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    expires_at: datetime
    effect: dict
    warnings: list[str]
    deviations: list[str]
    possible_duplicates: list[uuid.UUID]


class LegOut(BaseModel):
    kind: str
    category: str
    listing_id: uuid.UUID | None
    market: str | None
    ticker: str | None
    quantity: Dec | None
    currency: str | None
    amount: Dec | None
    cost_amount: Dec | None


class TransactionOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    type: str
    trade_date: date
    settlement_date: date
    fx_to_base: Dec | None
    fx_date: date | None
    fx_source: str | None
    split_from: Dec | None
    split_to: Dec | None
    contract_id: uuid.UUID | None
    contract_alias: str | None
    scheduled_date: date | None
    order_id: uuid.UUID | None
    legs: list[LegOut]
    reverses_id: uuid.UUID | None
    reversed_by_id: uuid.UUID | None
    replaces_id: uuid.UUID | None
    evidence_ids: list[uuid.UUID]
    source: str
    note: str | None
    recorded_at: datetime


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    next_cursor: str | None = Field(description="Nulo en la última página")
