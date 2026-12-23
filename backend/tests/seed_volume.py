"""Crea 5,000 movimientos ficticios para un usuario existente: python -m tests.seed_volume correo

Usa las mismas reglas de captura y el mismo rol que la API, sin recalcular el efecto de cada movimiento.
"""

import dataclasses
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select, text

from app.catalog.models import Institution, Instrument, Listing
from app.core.database import anonymous_tx
from app.identity.context import Context
from app.ledger.drafts import _insert
from app.ledger.legs import build_entry
from app.ledger.models import Account
from app.ledger.schemas import TransactionInput
from app.market_data.models import FxRate, Price

TOTAL = 5000
START = date(2016, 1, 4)


def movements(account, listings):
    """Dos depósitos y después ciclos de tres compras, un dividendo y una venta por ETF."""
    for currency in ("MXN", "USD"):
        yield {"type": "DEPOSIT", "currency": currency, "amount": Decimal(50_000_000)}, None
    for n in range(TOTAL // 2 - 2):
        listing = listings[(n // 5) % len(listings)]
        kind = ("BUY", "BUY", "BUY", "DIVIDEND", "SELL")[n % 5]
        fields = {"type": kind, "listing_id": listing.id, "trade_date": START + timedelta(days=n)}
        if kind == "DIVIDEND":
            fields |= {"currency": listing.currency, "amount": Decimal(20), "withholding": Decimal(2)}
        else:
            fields |= {"quantity": Decimal(3 if kind == "BUY" else 4), "unit_price": Decimal(100 + n % 37),
                       "fee": Decimal("1.50"), "vat": Decimal("0.24")}
            if listing.currency == "USD":
                fields |= {"fx_to_base": Decimal(18), "fx_date": fields["trade_date"], "fx_source": "Prueba"}
        yield fields, listing


def seed(email: str) -> int:
    with anonymous_tx() as db:
        user = db.execute(text("SELECT * FROM find_login(:e)"), {"e": email}).mappings().one()
    ctx, count = Context(user["user_id"], user["workspace_id"]), 0
    with ctx.tx() as db:
        institution = db.scalars(select(Institution)).first()
        accounts = [Account(id=uuid.uuid4(), workspace_id=ctx.workspace_id, institution_id=institution.id, alias=a)
                    for a in ("Bolsa", "Retiro")]
        instruments = [Instrument(id=uuid.uuid4(), workspace_id=ctx.workspace_id, name=f"ETF {n}") for n in range(10)]
        db.add_all([*accounts, *instruments])
        db.flush()
        listings = [
            Listing(id=uuid.uuid4(), workspace_id=ctx.workspace_id, instrument_id=i.id, market=m, ticker=f"V{n}",
                    currency=c)
            for n, i in enumerate(instruments) for m, c in (("SIC", "MXN"), ("US", "USD"))
        ]
        db.add_all(listings)
        db.flush()
        yesterday = date.today() - timedelta(days=1)
        db.add_all(
            Price(workspace_id=ctx.workspace_id, listing_id=item.id, price_date=yesterday, value=Decimal(130),
                  currency=item.currency, source="Prueba", kind="manual")
            for item in listings
        )
        db.add(FxRate(workspace_id=ctx.workspace_id, rate_date=yesterday, rate=Decimal("17.5"), source="Prueba"))
        for account in accounts:
            for fields, listing in movements(account, listings):
                data = TransactionInput(account_id=account.id, **{"trade_date": START, **fields})
                entry = build_entry(data, listing.currency if listing else None)
                _insert(db, ctx, dataclasses.replace(entry, id=uuid.uuid4()), None)
                count += 1
    return count


if __name__ == "__main__":
    print(f"{seed(sys.argv[1])} movimientos")
