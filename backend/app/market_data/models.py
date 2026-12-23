"""Precios y tipos de cambio. workspace_id nulo significa compartido (data-model.md)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.ledger.models import Money


class Price(Base):
    __tablename__ = "price"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None]
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listing.id"))
    price_date: Mapped[date]
    value: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str]
    source: Mapped[str]
    kind: Mapped[str]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class FxRate(Base):
    """MXN por 1 USD."""

    __tablename__ = "fx_rate"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None]
    base: Mapped[str] = mapped_column(default="USD")
    quote: Mapped[str] = mapped_column(default="MXN")
    rate_date: Mapped[date]
    rate: Mapped[Decimal] = mapped_column(Money)
    source: Mapped[str]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
