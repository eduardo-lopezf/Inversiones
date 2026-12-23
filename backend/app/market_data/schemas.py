import uuid
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.core.decimals import Dec


def _positive(value):
    if value <= 0:
        raise ValueError("Debe ser mayor que cero")
    return value


Positive = Annotated[Dec, AfterValidator(_positive)]
SourceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class PriceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_id: uuid.UUID
    price_date: date
    value: Positive
    source: SourceName


class RateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rate_date: date
    rate: Positive
    source: SourceName


class Quote(BaseModel):
    """Un precio o tipo de cambio con su origen. stale: tiene más de 7 días en la fecha consultada."""

    value: Dec
    date: date
    source: str
    stale: bool


class ListingQuote(Quote):
    listing_id: uuid.UUID


class RefreshOut(BaseModel):
    added: int
    latest: Quote | None
