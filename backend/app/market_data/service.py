"""Captura, actualización y selección del dato vigente a una fecha (data-model.md, research.md R12)."""

import uuid
from collections.abc import Iterable
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import Listing
from app.core.errors import invalid
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger.models import Transaction
from app.market_data.banxico import SOURCE as BANXICO
from app.market_data.models import FxRate, Price
from app.market_data.schemas import ListingQuote, PriceInput, Quote, RateInput, RefreshOut
from app.market_data.sources import SOURCES

STALE_AFTER = timedelta(days=7)
# Cubre puentes: el primer movimiento puede caer en días sin publicación
MARGIN = timedelta(days=10)


def _own_then_newest(model) -> list:
    """Para una misma fecha gana el dato del espacio y después el último registrado."""
    return [model.workspace_id.is_(None), model.recorded_at.desc()]


def latest_prices(db: Session, as_of: date, listing_ids: Iterable[uuid.UUID] | None = None) -> dict[uuid.UUID, Quote]:
    query = select(Price).where(Price.price_date <= as_of).ext(distinct_on(Price.listing_id))
    if listing_ids is not None:
        query = query.where(Price.listing_id.in_(set(listing_ids)))
    query = query.order_by(Price.listing_id, Price.price_date.desc(), *_own_then_newest(Price))
    return {
        p.listing_id: Quote(
            value=p.value, date=p.price_date, source=p.source, stale=as_of - p.price_date > STALE_AFTER
        )
        for p in db.scalars(query)
    }


def latest_rate(db: Session, as_of: date) -> Quote | None:
    query = select(FxRate).where(FxRate.rate_date <= as_of)
    row = db.scalars(query.order_by(FxRate.rate_date.desc(), *_own_then_newest(FxRate)).limit(1)).first()
    if row is None:
        return None
    return Quote(value=row.rate, date=row.rate_date, source=row.source, stale=as_of - row.rate_date > STALE_AFTER)


def add_price(ctx: Context, data: PriceInput) -> ListingQuote:
    with ctx.tx() as db:
        now = today(db)
        listing = db.get(Listing, data.listing_id)
        if listing is None:
            raise invalid({"listing_id": "No existe este ETF"})
        if data.price_date > now:
            raise invalid({"price_date": "No puede ser una fecha futura"})
        row = Price(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, listing_id=listing.id, price_date=data.price_date,
            value=data.value, currency=listing.currency, source=data.source, kind="manual",
        )
        db.add(row)
        audit.record(db, ctx, "price.create", row.id)
    return ListingQuote(
        listing_id=data.listing_id, value=data.value, date=data.price_date, source=data.source,
        stale=now - data.price_date > STALE_AFTER,
    )


def add_rate(ctx: Context, data: RateInput) -> Quote:
    with ctx.tx() as db:
        now = today(db)
        if data.rate_date > now:
            raise invalid({"rate_date": "No puede ser una fecha futura"})
        row = FxRate(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, rate_date=data.rate_date, rate=data.rate, source=data.source
        )
        db.add(row)
        audit.record(db, ctx, "fx_rate.create", row.id)
    return Quote(
        value=data.rate, date=data.rate_date, source=data.source, stale=now - data.rate_date > STALE_AFTER
    )


def _start(db: Session, end: date) -> date:
    """La primera consulta cubre desde el primer movimiento; las siguientes, solo los días recientes."""
    first_transaction = db.scalar(select(func.min(Transaction.trade_date)))
    needed = (first_transaction or end) - MARGIN
    first, last = db.execute(
        select(func.min(FxRate.rate_date), func.max(FxRate.rate_date))
        .where(FxRate.source == BANXICO, FxRate.workspace_id.is_not(None))
    ).one()
    if first is None or first > needed + 2 * MARGIN:
        return needed
    # Se repite una semana por si Banxico corrigió un dato
    return last - STALE_AFTER


def refresh_rates(ctx: Context) -> RefreshOut:
    with ctx.tx() as db:
        end = today(db)
        start = _start(db, end)
    # Fuera de la transacción: una respuesta lenta no debe retener la base
    received = SOURCES["banxico_fix"].fetch_rates(start, end)
    with ctx.tx() as db:
        # Dos ventanas abiertas a la vez no duplican datos
        db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"fx:{ctx.workspace_id}", 0))))
        query = (
            select(FxRate.rate_date, FxRate.rate)
            .where(FxRate.source == BANXICO, FxRate.workspace_id.is_not(None), FxRate.rate_date >= start)
            .ext(distinct_on(FxRate.rate_date))
            .order_by(FxRate.rate_date, FxRate.recorded_at.desc())
        )
        saved = {day: rate for day, rate in db.execute(query)}
        new = [
            FxRate(id=uuid.uuid4(), workspace_id=ctx.workspace_id, rate_date=day, rate=rate, source=BANXICO)
            for day, rate in dict(received).items()
            if day <= end and saved.get(day) != rate
        ]
        db.add_all(new)
        audit.record(db, ctx, "fx_rate.refresh")
        db.flush()
        return RefreshOut(added=len(new), latest=latest_rate(db, end))
