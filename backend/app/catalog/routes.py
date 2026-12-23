import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.catalog import service
from app.identity.dependencies import CurrentContext

router = APIRouter()
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Ticker = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20, pattern=r"^[\w.*/ -]+$")
]


class InstrumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    isin: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")] | None = None


class ListingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    market: Literal["SIC", "BMV", "US"]
    ticker: Ticker
    currency: Literal["MXN", "USD"]


class ListingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    market: str
    ticker: str
    currency: str


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    type: str
    isin: str | None
    listings: list[ListingOut]


@router.get("/instruments")
def search(ctx: CurrentContext, q: Annotated[str | None, Query(max_length=120)] = None) -> list[InstrumentOut]:
    with ctx.tx() as db:
        return [InstrumentOut.model_validate(i) for i in service.search(db, q)]


@router.post("/instruments", status_code=201)
def create_instrument(ctx: CurrentContext, data: InstrumentInput) -> InstrumentOut:
    return InstrumentOut.model_validate(service.create_instrument(ctx, data.name, data.isin))


@router.post("/instruments/{id}/listings", status_code=201)
def create_listing(ctx: CurrentContext, id: uuid.UUID, data: ListingInput) -> ListingOut:
    return ListingOut.model_validate(service.create_listing(ctx, id, data.market, data.ticker, data.currency))
