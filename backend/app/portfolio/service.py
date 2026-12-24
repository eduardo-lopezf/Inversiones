"""Portafolio calculado desde el libro y valuado en MXN con los precios vigentes a la fecha."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.catalog.models import MARKET_NAMES, Listing
from app.core.errors import not_found
from app.fixed_income import contracts as fixed_income
from app.identity.workspace import today
from app.ledger import accounts
from app.ledger.cost import replay
from app.ledger.positions import cash_balances
from app.ledger.queries import load_entries
from app.market_data.service import latest_prices, latest_rate
from app.portfolio.schemas import (
    AccountStatus,
    CashOut,
    ContractValue,
    ExposureListing,
    ExposureOut,
    PortfolioOut,
    PositionOut,
)
from app.portfolio.valuation import add_up, percent, total, value_holding
from app.reconciliation.status import latest_by_account

MISSING_RATE = "Tipo de cambio MXN por USD"


def _exposure(positions: list[PositionOut], total_mxn: Decimal | None) -> list[ExposureOut]:
    """Un ETF es uno solo aunque se tenga en varios mercados o cuentas."""
    grouped: dict[uuid.UUID, dict[uuid.UUID, list[PositionOut]]] = {}
    for p in positions:
        if p.quantity:
            grouped.setdefault(p.instrument_id, {}).setdefault(p.listing_id, []).append(p)
    exposure = []
    for instrument_id, by_listing in grouped.items():
        listings = [
            ExposureListing(
                listing_id=listing_id, market=same[0].market, ticker=same[0].ticker,
                value_mxn=add_up(p.value_mxn for p in same),
            )
            for listing_id, same in by_listing.items()
        ]
        value = add_up(x.value_mxn for x in listings)
        name = next(iter(by_listing.values()))[0].name
        exposure.append(
            ExposureOut(
                instrument_id=instrument_id, name=name, value_mxn=value, share_pct=percent(value, total_mxn),
                listings=listings,
            )
        )
    return sorted(exposure, key=lambda e: (e.value_mxn is None, -(e.value_mxn or 0), e.name))


def portfolio(db: Session, as_of: date | None, account_id: uuid.UUID | None, market: str | None) -> PortfolioOut:
    as_of = as_of or today(db)
    owned = {a.id: a for a in accounts.every(db)}
    if account_id and account_id not in owned:
        raise not_found("la cuenta")

    entries = load_entries(db, account_id)
    holdings = replay(entries, as_of)
    query = select(Listing).options(joinedload(Listing.instrument)).where(Listing.id.in_({k[1] for k in holdings}))
    listings = {x.id: x for x in db.scalars(query)}

    prices = latest_prices(db, as_of, listings)
    rate = latest_rate(db, as_of)
    rates = {"MXN": Decimal(1), "USD": rate.value if rate else None}

    positions, valued, missing = [], [], set()
    for (account, listing_id), h in holdings.items():
        listing = listings[listing_id]
        if market and listing.market != market:
            continue
        price = prices.get(listing_id)
        v = value_holding(h, price.value if price else None, rates[listing.currency])
        valued.append((h, v))
        if v.value is None:
            missing.add(f"Precio de {listing.ticker} ({MARKET_NAMES[listing.market]})")
        if h.quantity and rates[listing.currency] is None:
            missing.add(MISSING_RATE)
        positions.append(
            PositionOut(
                account_id=account, instrument_id=listing.instrument_id, listing_id=listing_id,
                name=listing.instrument.name, market=listing.market, ticker=listing.ticker, currency=listing.currency,
                quantity=h.quantity, cost=h.cost, cost_mxn=h.cost_mxn, value=v.value, value_mxn=v.value_mxn,
                realized_gain=h.realized, realized_gain_mxn=h.realized_mxn,
                realized_asset_effect_mxn=h.realized_asset_effect_mxn,
                realized_fx_effect_mxn=h.realized_fx_effect_mxn,
                unrealized_gain=v.gain, unrealized_gain_mxn=v.gain_mxn, unrealized_return_pct=v.return_pct,
                asset_effect_mxn=v.asset_effect_mxn, fx_effect_mxn=v.fx_effect_mxn,
                price=price, fx=rate if listing.currency == "USD" else None,
            )
        )
    positions.sort(key=lambda p: (p.quantity == 0, p.ticker, p.market, owned[p.account_id].alias.lower()))

    cash = []
    if not market:
        for (account, currency), balance in sorted(cash_balances(entries, as_of).items(), key=lambda kv: str(kv[0])):
            if balance.total == 0:
                value_mxn = Decimal(0)
            elif rates[currency] is None:
                value_mxn = None
                missing.add(MISSING_RATE)
            else:
                value_mxn = balance.total * rates[currency]
            cash.append(
                CashOut(
                    account_id=account, currency=currency, total=balance.total, available=balance.available,
                    value_mxn=value_mxn,
                )
            )

    # Un contrato vale su capital vigente y solo existe en pesos (research.md R7 de 002)
    contracts = [] if market else [
        ContractValue(
            contract_id=c.id, account_id=c.account_id, product=c.product, alias=c.alias, status=c.status,
            currency=c.currency, principal=c.principal, value_mxn=c.principal, accrued_interest=c.accrued_interest,
            maturity_date=c.maturity_date,
        )
        for c in fixed_income.every(db, as_of, loaded=entries) if c.principal
    ]

    # Suma de lo valuable: complete y missing avisan si falta algo
    securities_mxn, cash_mxn, fixed_income_mxn = (
        sum((x.value_mxn for x in part if x.value_mxn is not None), Decimal(0)) for part in (positions, cash, contracts)
    )
    total_mxn = securities_mxn + cash_mxn + fixed_income_mxn
    totals = total(valued)
    missing = sorted(missing)
    reconciled = latest_by_account(db)
    return PortfolioOut(
        as_of=as_of, base_currency="MXN", complete=not missing, missing=missing, total_mxn=total_mxn,
        securities_mxn=securities_mxn, fixed_income_mxn=fixed_income_mxn, cash_mxn=cash_mxn, includes_cash=not market,
        cost_mxn=totals.cost_mxn, unrealized_gain_mxn=totals.gain_mxn, unrealized_return_pct=totals.return_pct,
        fx=rate, positions=positions, cash=cash,
        contracts=contracts,
        exposure=_exposure(positions, None if missing else total_mxn),
        reconciliation=[
            AccountStatus(account_id=a.id, alias=a.alias, status=status, as_of=reconciled_on)
            for a in owned.values()
            if account_id in (None, a.id)
            for status, reconciled_on in [reconciled.get(a.id, ("never", None))]
        ],
    )
