"""Libro contable de solo inserción (data-model.md). La base de datos también impide editarlo."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Numeric, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.catalog.models import Institution, Listing
from app.core.database import Base

Money = Numeric(28, 10)


class Account(Base):
    __tablename__ = "account"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institution.id"))
    alias: Mapped[str]
    last4: Mapped[str | None]
    opened_on: Mapped[date | None]
    status: Mapped[str] = mapped_column(default="active")
    institution: Mapped[Institution] = relationship()


class Transaction(Base):
    __tablename__ = "transaction"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    workspace_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id"))
    type: Mapped[str]
    trade_date: Mapped[date]
    settlement_date: Mapped[date]
    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    fx_to_base: Mapped[Decimal | None] = mapped_column(Money)
    fx_date: Mapped[date | None]
    fx_source: Mapped[str | None]
    split_from: Mapped[Decimal | None] = mapped_column(Money)
    split_to: Mapped[Decimal | None] = mapped_column(Money)
    contract_id: Mapped[uuid.UUID | None]
    order_id: Mapped[uuid.UUID | None]
    scheduled_date: Mapped[date | None]
    reverses_id: Mapped[uuid.UUID | None]
    replaces_id: Mapped[uuid.UUID | None]
    source: Mapped[str] = mapped_column(default="manual")
    source_ref: Mapped[str | None]
    connector_version: Mapped[str | None]
    note: Mapped[str | None]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    legs: Mapped[list[TransactionLeg]] = relationship(order_by="TransactionLeg.position")


class TransactionLeg(Base):
    __tablename__ = "transaction_leg"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    transaction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("transaction.id"))
    position: Mapped[int]
    kind: Mapped[str]
    category: Mapped[str]
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listing.id"))
    quantity: Mapped[Decimal | None] = mapped_column(Money)
    currency: Mapped[str | None]
    amount: Mapped[Decimal | None] = mapped_column(Money)
    cost_amount: Mapped[Decimal | None] = mapped_column(Money)
    listing: Mapped[Listing | None] = relationship()


class TransactionDraft(Base):
    __tablename__ = "transaction_draft"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    payload: Mapped[dict] = mapped_column(JSONB)
    effect: Mapped[dict] = mapped_column(JSONB)
    warnings: Mapped[list[str]] = mapped_column(JSONB)
    deviations: Mapped[list[str]] = mapped_column(JSONB)
    possible_duplicates: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID))
    status: Mapped[str] = mapped_column(default="pending")
    transaction_id: Mapped[uuid.UUID | None]
    contract_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
