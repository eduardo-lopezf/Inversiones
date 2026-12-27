"""Orden fijo de bloqueos: primero las órdenes del espacio y después la cuenta (003, research.md R6)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session


def lock_orders(db: Session, workspace_id: uuid.UUID) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"orders:{workspace_id}", 0))))
