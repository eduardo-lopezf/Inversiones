import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.catalog.models import Listing
from app.core.database import Base
from app.ledger.models import Money


class Reconciliation(Base):
    __tablename__ = "reconciliation"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id"))
    as_of: Mapped[date]
    status: Mapped[str]
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence.id"))
    items: Mapped[list[ReconciliationItem]] = relationship(
        order_by="ReconciliationItem.position", cascade="all, delete-orphan"
    )


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_item"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    reconciliation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reconciliation.id"))
    position: Mapped[int]
    kind: Mapped[str]
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listing.id"))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contract.id"))
    # Cómo aparece en el estado de cuenta un contrato que no está registrado
    reference: Mapped[str | None]
    currency: Mapped[str | None]
    observed: Mapped[Decimal | None] = mapped_column(Money)
    calculated: Mapped[Decimal] = mapped_column(Money)
    difference: Mapped[Decimal] = mapped_column(Money)
    listing: Mapped[Listing | None] = relationship()
