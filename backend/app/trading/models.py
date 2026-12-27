"""Límites, reglas y órdenes (data-model.md de 003). Todo es de solo inserción: vale lo último registrado."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, SmallInteger, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.catalog.models import Listing
from app.core.database import Base
from app.ledger.models import Money


class Recorded:
    workspace_id: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class TradingControl(Recorded, Base):
    __tablename__ = "trading_control"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str]
    recorded_by: Mapped[uuid.UUID | None]


class TradingLimitsListing(Base):
    __tablename__ = "trading_limits_listing"

    limits_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trading_limits.id"), primary_key=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listing.id"), primary_key=True)
    workspace_id: Mapped[uuid.UUID]


class TradingLimits(Recorded, Base):
    __tablename__ = "trading_limits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    max_order_mxn: Mapped[Decimal] = mapped_column(Money)
    max_month_mxn: Mapped[Decimal] = mapped_column(Money)
    max_price_age_days: Mapped[int] = mapped_column(SmallInteger)
    recorded_by: Mapped[uuid.UUID]
    listings: Mapped[list[TradingLimitsListing]] = relationship(lazy="selectin")

    @property
    def listing_ids(self) -> set[uuid.UUID]:
        return {row.listing_id for row in self.listings}


class TradingFees(Recorded, Base):
    __tablename__ = "trading_fees"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID]
    commission_rate: Mapped[Decimal] = mapped_column(Money)
    vat_rate: Mapped[Decimal] = mapped_column(Money)
    recorded_by: Mapped[uuid.UUID]


class SaleTaxRate(Recorded, Base):
    __tablename__ = "sale_tax_rate"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    listing_id: Mapped[uuid.UUID]
    country: Mapped[str]
    rate: Mapped[Decimal] = mapped_column(Money)
    valid_from: Mapped[date]
    source: Mapped[str]
    recorded_by: Mapped[uuid.UUID]


class InvestmentTarget(Base):
    __tablename__ = "investment_target"

    rules_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investment_rules.id"), primary_key=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    listing_id: Mapped[uuid.UUID]
    workspace_id: Mapped[uuid.UUID]
    weight: Mapped[Decimal] = mapped_column(Money)


class InvestmentRules(Recorded, Base):
    __tablename__ = "investment_rules"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID]
    currency: Mapped[str]
    tolerance: Mapped[Decimal] = mapped_column(Money)
    allow_sells: Mapped[bool]
    contribution_amount: Mapped[Decimal | None] = mapped_column(Money)
    contribution_days: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    recorded_by: Mapped[uuid.UUID]
    targets: Mapped[list[InvestmentTarget]] = relationship(
        lazy="selectin", order_by="InvestmentTarget.weight.desc(), InvestmentTarget.instrument_id"
    )


class OrderProposal(Recorded, Base):
    __tablename__ = "order_proposal"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str]
    mode: Mapped[str]
    rules_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    amount: Mapped[Decimal | None] = mapped_column(Money)
    result: Mapped[dict] = mapped_column(JSONB)


class TradeOrder(Recorded, Base):
    __tablename__ = "trade_order"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    mode: Mapped[str]
    proposal_id: Mapped[uuid.UUID | None]
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID]
    rationale: Mapped[str | None]


class TradingRequest(Recorded, Base):
    __tablename__ = "trading_request"

    workspace_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    order_id: Mapped[uuid.UUID | None]
    proposal_id: Mapped[uuid.UUID | None]


class OrderTerms(Recorded, Base):
    __tablename__ = "order_terms"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listing.id"))
    side: Mapped[str]
    quantity: Mapped[Decimal] = mapped_column(Money)
    limit_price: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str]
    commission_rate: Mapped[Decimal] = mapped_column(Money)
    vat_rate: Mapped[Decimal] = mapped_column(Money)
    fx_to_base: Mapped[Decimal | None] = mapped_column(Money)
    fx_date: Mapped[date | None]
    fx_source: Mapped[str | None]
    valid_until: Mapped[date]
    recorded_by_type: Mapped[str]
    recorded_by: Mapped[uuid.UUID]
    listing: Mapped[Listing] = relationship(lazy="joined", innerjoin=True)


class OrderApproval(Base):
    __tablename__ = "order_approval"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID]
    terms_id: Mapped[uuid.UUID]
    approved_by: Mapped[uuid.UUID]
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    second_factor_id: Mapped[uuid.UUID]
    totp_step: Mapped[int] = mapped_column(BigInteger)


class OrderEvent(Recorded, Base):
    __tablename__ = "order_event"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    outcome: Mapped[str | None]
    recorded_by: Mapped[uuid.UUID]


class PracticeFill(Recorded, Base):
    __tablename__ = "practice_fill"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal] = mapped_column(Money)
    fee: Mapped[Decimal] = mapped_column(Money)
    vat: Mapped[Decimal] = mapped_column(Money)
    trade_date: Mapped[date]
    recorded_by: Mapped[uuid.UUID]
