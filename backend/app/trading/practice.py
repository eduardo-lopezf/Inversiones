"""Práctica: el libro real en memoria, más efectivo ficticio y ejecuciones simuladas (003, research.md R10).

Nada de aquí se escribe en el libro, y el cálculo real nunca lee estas ejecuciones.
"""

import uuid
from datetime import date
from decimal import Decimal

from app.ledger.cost import InsufficientPosition, replay
from app.ledger.entries import Entry
from app.ledger.legs import build_entry
from app.ledger.schemas import TransactionInput
from app.trading.models import OrderTerms, PracticeFill

CASH = {"MXN": Decimal("100000.00"), "USD": Decimal("5000.00")}
# Antes que cualquier movimiento
START = date(1970, 1, 1)
# Después de los movimientos reales del mismo día
AFTER = 2**62


def _cash_entries(account_id: uuid.UUID) -> list[Entry]:
    return [
        build_entry(
            TransactionInput(account_id=account_id, type="DEPOSIT", trade_date=START, currency=currency, amount=amount),
            None,
        ).stored(uuid.uuid4(), 0)
        for currency, amount in CASH.items()
    ]


def fill_entry(fill: PracticeFill, terms: OrderTerms, position: int) -> Entry:
    data = TransactionInput(
        account_id=terms.account_id, type=terms.side, trade_date=fill.trade_date, listing_id=terms.listing_id,
        quantity=fill.quantity, unit_price=fill.price, fee=fill.fee, vat=fill.vat,
        fx_to_base=terms.fx_to_base, fx_date=terms.fx_date, fx_source=terms.fx_source,
    )
    return build_entry(data, terms.currency).stored(fill.id, AFTER + position)


def with_practice(
    account_id: uuid.UUID, entries: list[Entry], fills: list[tuple[PracticeFill, OrderTerms]]
) -> tuple[list[Entry], bool]:
    """El libro como quedaría en la práctica. Falso si un movimiento real hizo imposible la secuencia."""
    base = [*entries, *_cash_entries(account_id)]
    everything = [*base, *(fill_entry(f, terms, n) for n, (f, terms) in enumerate(fills))]
    try:
        replay(everything)
    except InsufficientPosition:
        return base, False
    return everything, True
