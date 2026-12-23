"""Catálogo. workspace_id nulo significa compartido y de solo lectura (data-model.md)."""

import uuid

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

MARKET_NAMES = {"SIC": "SIC", "BMV": "BMV", "US": "EE. UU."}


class Institution(Base):
    __tablename__ = "institution"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    country: Mapped[str]


class Instrument(Base):
    __tablename__ = "instrument"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None]
    name: Mapped[str]
    type: Mapped[str] = mapped_column(default="ETF")
    isin: Mapped[str | None]
    listings: Mapped[list[Listing]] = relationship(
        back_populates="instrument", order_by="Listing.market, Listing.ticker"
    )


class Listing(Base):
    __tablename__ = "listing"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None]
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instrument.id"))
    market: Mapped[str]
    ticker: Mapped[str]
    currency: Mapped[str]
    instrument: Mapped[Instrument] = relationship(back_populates="listings")
