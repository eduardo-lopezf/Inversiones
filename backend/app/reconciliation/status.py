"""Estado de conciliación por cuenta. Aparte del servicio, para que el libro pueda usarlo sin depender de él."""

import uuid
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.reconciliation.models import Reconciliation


def mark_for_review(db: Session, account_id: uuid.UUID, since: date) -> None:
    """Un movimiento con esa fecha pudo cambiar los saldos de toda conciliación igual o posterior."""
    db.execute(
        update(Reconciliation)
        .where(
            Reconciliation.account_id == account_id, Reconciliation.as_of >= since, Reconciliation.status == "balanced"
        )
        .values(status="needs_review")
        .execution_options(synchronize_session=False)
    )


def latest_by_account(db: Session) -> dict[uuid.UUID, tuple[str, date]]:
    query = (
        select(Reconciliation.account_id, Reconciliation.status, Reconciliation.as_of)
        .ext(distinct_on(Reconciliation.account_id))
        .order_by(Reconciliation.account_id, Reconciliation.as_of.desc(), Reconciliation.observed_at.desc())
    )
    return {account_id: (status, as_of) for account_id, status, as_of in db.execute(query)}
