import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.decimals import Amount, Dec
from app.ledger.schemas import Currency


def _not_negative(value):
    if value < 0:
        raise ValueError("No puede ser negativo")
    return value


def _positive(value):
    if value <= 0:
        raise ValueError("Debe ser mayor que 0")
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


class ObservedContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_id: uuid.UUID
    principal: Annotated[Amount, AfterValidator(_not_negative)]


class UnknownContract(BaseModel):
    """Aparece en el estado de cuenta, pero no en el registro."""

    model_config = ConfigDict(extra="forbid")

    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    currency: Literal["MXN"]
    principal: Annotated[Amount, AfterValidator(_positive)]


class ReconciliationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    as_of: date
    evidence_id: uuid.UUID | None = None
    securities: Annotated[list[ObservedSecurity], Field(max_length=500)]
    cash: Annotated[list[ObservedCash], Field(max_length=2)]
    contracts: Annotated[list[ObservedContract], Field(max_length=500)] = []
    unknown_contracts: Annotated[list[UnknownContract], Field(max_length=50)] = []


class ItemOut(BaseModel):
    kind: str
    listing_id: uuid.UUID | None
    contract_id: uuid.UUID | None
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
