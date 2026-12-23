"""Costo promedio por cuenta y listado, en moneda original y en MXN. Función pura (research.md R6).

Adaptado de Fintrack, backend/apps/portfolio/services.py, `_process_wac` (commit 7e340e3, licencia MIT).
Cambios: cada cuenta y listado lleva su propio saldo, la sobreventa es un error, el costo desconocido no se
sustituye por cero, los splits usan su razón y se separa el efecto cambiario.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from app.core.decimals import CONTEXT, store
from app.ledger.entries import Entry, effective

ZERO = Decimal(0)
Key = tuple[uuid.UUID, uuid.UUID]


@dataclass
class Holding:
    quantity: Decimal = ZERO
    # None significa desconocido, nunca cero
    cost: Decimal | None = ZERO
    cost_mxn: Decimal | None = ZERO
    realized: Decimal | None = ZERO
    realized_mxn: Decimal | None = ZERO
    realized_asset_effect_mxn: Decimal | None = ZERO
    realized_fx_effect_mxn: Decimal | None = ZERO


class InsufficientPosition(Exception):
    def __init__(self, listing_id: uuid.UUID, day: date, available: Decimal, requested: Decimal):
        super().__init__("insufficient_position")
        self.listing_id, self.day, self.available, self.requested = listing_id, day, available, requested


def _add(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return None if a is None or b is None else a + b


def _net_cash(entry: Entry, *categories: str) -> Decimal:
    return sum((leg.amount for leg in entry.legs if leg.kind == "CASH" and leg.category in categories), ZERO)


def _acquire(h: Holding, quantity: Decimal, cost: Decimal | None, rate: Decimal) -> None:
    h.quantity += quantity
    h.cost = _add(h.cost, cost)
    h.cost_mxn = _add(h.cost_mxn, None if cost is None else cost * rate)


def _dispose(h: Holding, quantity: Decimal, proceeds: Decimal, rate: Decimal) -> None:
    if h.cost is None or h.cost_mxn is None:
        h.realized = h.realized_mxn = h.realized_asset_effect_mxn = h.realized_fx_effect_mxn = None
    else:
        everything = quantity == h.quantity
        sold = h.cost if everything else h.cost * quantity / h.quantity
        sold_mxn = h.cost_mxn if everything else h.cost_mxn * quantity / h.quantity
        h.cost -= sold
        h.cost_mxn -= sold_mxn
        h.realized = _add(h.realized, proceeds - sold)
        h.realized_mxn = _add(h.realized_mxn, proceeds * rate - sold_mxn)
        h.realized_asset_effect_mxn = _add(h.realized_asset_effect_mxn, (proceeds - sold) * rate)
        h.realized_fx_effect_mxn = _add(h.realized_fx_effect_mxn, sold * rate - sold_mxn)
    h.quantity -= quantity
    if h.quantity == 0:
        h.cost = h.cost_mxn = ZERO


def replay(entries: list[Entry], as_of: date | None = None) -> dict[Key, Holding]:
    """Recorre el libro y devuelve cada posición. Lanza InsufficientPosition si alguna fecha queda en negativo."""
    holdings: dict[Key, Holding] = {}
    with localcontext(CONTEXT):
        for entry in effective(entries, as_of):
            leg = entry.security
            if leg is None:
                continue
            h = holdings.setdefault((entry.account_id, leg.listing_id), Holding())
            rate = entry.fx_to_base or Decimal(1)
            match entry.type:
                case "OPENING":
                    _acquire(h, leg.quantity, leg.cost_amount, rate)
                case "BUY":
                    _acquire(h, leg.quantity, -_net_cash(entry, "principal", "fee", "vat"), rate)
                case "SELL":
                    quantity = -leg.quantity
                    if quantity > h.quantity:
                        raise InsufficientPosition(leg.listing_id, entry.trade_date, h.quantity, quantity)
                    _dispose(h, quantity, _net_cash(entry, "principal", "fee", "vat"), rate)
                case "SPLIT":
                    h.quantity = store(h.quantity * entry.split_to / entry.split_from)
    return holdings
