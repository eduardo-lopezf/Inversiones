"""Correcciones: reversa del original y, de forma opcional, un movimiento que lo sustituye (research.md R4)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Problem, not_found
from app.ledger.entries import Entry
from app.ledger.legs import reversal_of
from app.ledger.models import Transaction
from app.ledger.queries import to_entry


def original_account(db: Session, original_id: uuid.UUID) -> uuid.UUID:
    account_id = db.scalar(select(Transaction.account_id).where(Transaction.id == original_id))
    if account_id is None:
        raise not_found("el movimiento")
    return account_id


def reverse(db: Session, original_id: uuid.UUID, reason: str) -> Entry:
    """Debe llamarse con la cuenta bloqueada, para que dos correcciones no reviertan lo mismo."""
    original = db.get(Transaction, original_id)
    if original is None:
        raise not_found("el movimiento")
    if original.type == "REVERSAL":
        raise Problem(409, "not_correctable", "Una reversa no se puede corregir. Captura el movimiento de nuevo")
    if db.scalar(select(Transaction.id).where(Transaction.reverses_id == original_id)):
        raise Problem(409, "already_reversed", "Este movimiento ya fue corregido")
    return reversal_of(to_entry(original), reason)
