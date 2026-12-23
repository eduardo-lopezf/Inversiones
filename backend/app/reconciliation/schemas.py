import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.decimals import Amount, Dec
from app.ledger.schemas import Currency


def _not_negative(value):
    if value < 0:
        raise ValueError("No puede ser negativo")
    return value


class ObservedSecurity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_id: uuid.UUID
    quantity: Annotated[Dec, AfterValidator(_not_negative)]


class ObservedCash(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency
    total: Amount
    available: Amount | None = None


class ReconciliationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    as_of: date
    evidence_id: uuid.UUID | None = None
    securities: Annotated[list[ObservedSecurity], Field(max_length=500)]
    cash: Annotated[list[ObservedCash], Field(max_length=2)]


class ItemOut(BaseModel):
    kind: str
    listing_id: uuid.UUID | None
    currency: str | None
    label: str
    observed: Dec | None
    calculated: Dec
    difference: Dec


class ReconciliationOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    as_of: date
    status: str
    observed_at: datetime
    evidence_id: uuid.UUID | None
    items: list[ItemOut]
