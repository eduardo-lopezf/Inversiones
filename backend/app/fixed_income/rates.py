"""Tasas anuales de retención sobre el capital, por país fiscal y año. Solo sirven para estimar (research.md R5)."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import invalid
from app.fixed_income.models import WithholdingRate
from app.identity.context import Context
from app.identity.models import Workspace


def current(db: Session) -> dict[int, WithholdingRate]:
    """La del espacio vale sobre la compartida; entre iguales, la más reciente. Un año sin tasa no aparece."""
    r = WithholdingRate
    query = (
        select(r).where(r.country == select(Workspace.tax_country).scalar_subquery())
        .ext(distinct_on(r.year)).order_by(r.year, r.workspace_id.is_(None), r.recorded_at.desc())
    )
    return {row.year: row for row in db.scalars(query)}


def by_year(db: Session) -> dict[int, Decimal]:
    return {year: row.rate for year, row in current(db).items()}


def record(ctx: Context, year: int, rate: Decimal, source: str) -> WithholdingRate:
    if not 0 <= rate <= 1:
        raise invalid({"rate": "Debe ser una fracción de 0 a 1: 0.009 significa 0.90 %"})
    with ctx.tx() as db:
        country = db.scalars(select(Workspace.tax_country)).one()
        row = WithholdingRate(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, country=country, year=year, rate=rate, source=source
        )
        db.add(row)
        db.flush()
        db.refresh(row)
        audit.record(db, ctx, "withholding_rate.create", row.id)
        return row
