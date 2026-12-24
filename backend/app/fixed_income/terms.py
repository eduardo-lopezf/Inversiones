"""Condiciones vigentes de cada contrato. Aparte del servicio, para que el libro pueda usarlas sin depender de él."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.fixed_income.models import Contract, ContractTerms
from app.fixed_income.schedule import Terms


@dataclass(frozen=True)
class Known:
    """Un contrato con sus condiciones, ya registrado o propuesto en un borrador."""

    id: uuid.UUID
    account_id: uuid.UUID
    product: str
    currency: str
    alias: str
    last4: str | None
    terms: Terms


def current(
    db: Session, ids: Collection[uuid.UUID] | None = None, account_id: uuid.UUID | None = None
) -> dict[uuid.UUID, Known]:
    t = ContractTerms
    query = (
        select(Contract, t).join(t, t.contract_id == Contract.id)
        .ext(distinct_on(t.contract_id)).order_by(t.contract_id, t.recorded_at.desc(), t.id)
    )
    if ids is not None:
        query = query.where(Contract.id.in_(ids))
    if account_id:
        query = query.where(Contract.account_id == account_id)
    return {
        c.id: Known(
            id=c.id, account_id=c.account_id, product=c.product, currency=c.currency, alias=v.alias, last4=v.last4,
            terms=Terms(v.annual_rate, v.start_date, tuple(v.payment_dates), v.interest_basis, v.withholding_basis),
        )
        for c, v in db.execute(query)
    }
