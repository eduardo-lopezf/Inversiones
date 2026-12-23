import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.audit import service as audit
from app.catalog.models import Instrument, Listing
from app.core.errors import Problem, not_found
from app.identity.context import Context


def search(db: Session, text: str | None) -> list[Instrument]:
    query = select(Instrument).options(selectinload(Instrument.listings)).order_by(func.lower(Instrument.name))
    if text and (text := text.strip().lower()):
        matches = [
            func.lower(Instrument.name).contains(text, autoescape=True),
            func.lower(Instrument.isin).contains(text, autoescape=True),
            Instrument.listings.any(func.lower(Listing.ticker).contains(text, autoescape=True)),
        ]
        query = query.where(or_(*matches))
    return list(db.scalars(query.limit(200)))


def create_instrument(ctx: Context, name: str, isin: str | None) -> Instrument:
    instrument = Instrument(id=uuid.uuid4(), workspace_id=ctx.workspace_id, name=name, isin=isin, listings=[])
    try:
        with ctx.tx() as db:
            db.add(instrument)
            db.flush()
            audit.record(db, ctx, "instrument.create", instrument.id)
    except IntegrityError as error:
        raise Problem(409, "instrument_exists", "Ya registraste un ETF con ese ISIN") from error
    return instrument


def create_listing(ctx: Context, instrument_id: uuid.UUID, market: str, ticker: str, currency: str) -> Listing:
    listing = Listing(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, instrument_id=instrument_id,
        market=market, ticker=ticker, currency=currency,
    )
    try:
        with ctx.tx() as db:
            if db.get(Instrument, instrument_id) is None:
                raise not_found("el ETF")
            db.add(listing)
            db.flush()
            audit.record(db, ctx, "listing.create", listing.id)
    except IntegrityError as error:
        raise Problem(409, "listing_exists", f"{ticker} ya está registrado en ese mercado") from error
    return listing
