"""Metadatos de cada archivo. El contenido vive en disco (research.md R13)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    sha256: Mapped[str]
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    original_name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TransactionEvidence(Base):
    __tablename__ = "transaction_evidence"

    transaction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("transaction.id"), primary_key=True)
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence.id"), primary_key=True)
    workspace_id: Mapped[uuid.UUID]
