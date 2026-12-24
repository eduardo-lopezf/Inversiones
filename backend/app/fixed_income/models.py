"""Contratos a plazo. Solo inserción: corregir condiciones agrega una versión (data-model.md de 002)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.ledger.models import Money


class WithholdingRate(Base):
    """workspace_id nulo significa compartida e incluida con la aplicación."""

    __tablename__ = "withholding_rate"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None]
    country: Mapped[str]
    year: Mapped[int]
    rate: Mapped[Decimal] = mapped_column(Money)
    source: Mapped[str]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class Contract(Base):
    __tablename__ = "contract"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id"))
    product: Mapped[str]
    currency: Mapped[str]


class ContractTerms(Base):
    __tablename__ = "contract_terms"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contract.id"))
    alias: Mapped[str]
    last4: Mapped[str | None]
    annual_rate: Mapped[Decimal] = mapped_column(Money)
    start_date: Mapped[date]
    # En orden; la última es el vencimiento
    payment_dates: Mapped[list[date]] = mapped_column(ARRAY(Date))
    interest_basis: Mapped[int]
    withholding_basis: Mapped[int]
    reason: Mapped[str | None]
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class TaxCertificate(Base):
    """Lo que reporta la institución. Capturar de nuevo agrega un registro y vale el más reciente."""

    __tablename__ = "tax_certificate"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id"))
    year: Mapped[int]
    currency: Mapped[str]
    nominal_interest: Mapped[Decimal] = mapped_column(Money)
    withholding: Mapped[Decimal] = mapped_column(Money)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence.id"))
    recorded_by: Mapped[uuid.UUID]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
