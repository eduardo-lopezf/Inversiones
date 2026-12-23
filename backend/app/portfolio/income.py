"""Dividendos y retenciones por periodo, ETF y moneda."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.catalog.models import Listing
from app.core.errors import invalid
from app.ledger.entries import effective
from app.ledger.queries import load_entries
from app.portfolio.schemas import IncomeItem, IncomeOut, IncomeTotal


def income(db: Session, start: date, end: date) -> IncomeOut:
    if start > end:
        raise invalid({"to": "Debe ser igual o posterior a la fecha inicial"})
    # Ingreso bruto y retención, por listado y moneda
    sums: dict[tuple, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for entry in effective(load_entries(db, types=("DIVIDEND", "REVERSAL")), end):
        if entry.type != "DIVIDEND" or entry.trade_date < start:
            continue
        for leg in entry.legs:
            if leg.kind == "CASH":
                amounts = sums[entry.security.listing_id, leg.currency]
                if leg.category == "income":
                    amounts[0] += leg.amount
                else:
                    amounts[1] -= leg.amount

    query = select(Listing).options(joinedload(Listing.instrument)).where(Listing.id.in_({k[0] for k in sums}))
    listings = {x.id: x for x in db.scalars(query)}
    items, totals = [], defaultdict(lambda: [Decimal(0), Decimal(0)])
    for (listing_id, currency), (gross, withheld) in sums.items():
        listing = listings[listing_id]
        items.append(
            IncomeItem(
                instrument_id=listing.instrument_id, listing_id=listing_id, name=listing.instrument.name,
                market=listing.market, ticker=listing.ticker,
                currency=currency, gross=gross, withholding=withheld, net=gross - withheld,
            )
        )
        totals[currency][0] += gross
        totals[currency][1] += withheld
    items.sort(key=lambda i: (i.ticker, i.market, i.currency))
    return IncomeOut(
        date_from=start, date_to=end, items=items,
        totals=[
            IncomeTotal(currency=c, gross=gross, withholding=withheld, net=gross - withheld)
            for c, (gross, withheld) in sorted(totals.items())
        ],
    )
