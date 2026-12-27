"""Reglas de inversión por cuenta: distribución objetivo, tolerancia y aportación."""

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Listing
from app.core.errors import invalid
from app.identity.context import Context
from app.ledger.models import Account
from app.trading.models import InvestmentRules, InvestmentTarget
from app.trading.schemas import Rules, Target


def _check(db: Session, data: Rules) -> dict[uuid.UUID, Listing]:
    if db.get(Account, data.account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    if data.contribution_days and data.contribution_amount is None:
        raise invalid({"contribution_amount": "Indica el importe de cada aportación"})
    if sum(t.weight for t in data.targets) != 100:
        raise invalid({"targets": "Los porcentajes deben sumar exactamente 100"})
    listings = {t.listing_id: db.get(Listing, t.listing_id) for t in data.targets}
    seen = set()
    for n, target in enumerate(data.targets):
        listing, field = listings[target.listing_id], f"targets.{n}.listing_id"
        if listing is None:
            raise invalid({field: "No existe este ETF"})
        if listing.currency != data.currency:
            raise invalid({field: f"Cotiza en {listing.currency} y estas reglas son en {data.currency}"})
        if listing.instrument_id in seen:
            raise invalid({field: "Este ETF ya está en la distribución"})
        seen.add(listing.instrument_id)
    return listings


def add(ctx: Context, db: Session, data: Rules) -> uuid.UUID:
    listings = _check(db, data)
    row = InvestmentRules(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, account_id=data.account_id, currency=data.currency,
        tolerance=data.tolerance, allow_sells=data.allow_sells, contribution_amount=data.contribution_amount,
        contribution_days=sorted(data.contribution_days), recorded_by=ctx.user_id,
        targets=[
            InvestmentTarget(
                instrument_id=listings[t.listing_id].instrument_id, listing_id=t.listing_id,
                workspace_id=ctx.workspace_id, weight=t.weight,
            )
            for t in data.targets
        ],
    )
    db.add(row)
    return row.id


def latest(db: Session) -> list[InvestmentRules]:
    """La versión vigente de cada cuenta."""
    # La última de cada cuenta queda al final
    rows = db.scalars(select(InvestmentRules).order_by(InvestmentRules.recorded_at))
    return list({r.account_id: r for r in rows}.values())


def current(db: Session) -> list[Rules]:
    return [
        Rules(
            account_id=r.account_id, currency=r.currency, tolerance=r.tolerance, allow_sells=r.allow_sells,
            contribution_amount=r.contribution_amount, contribution_days=r.contribution_days,
            targets=[Target(listing_id=t.listing_id, weight=t.weight) for t in r.targets],
        )
        for r in latest(db)
    ]


def last_scheduled(days: list[int], today: date) -> date | None:
    """La fecha de aportación más reciente, hoy incluido."""
    if not days:
        return None
    if past := [d for d in days if d <= today.day]:
        return today.replace(day=max(past))
    return (today.replace(day=1) - timedelta(days=1)).replace(day=max(days))
