"""Efectivo a una fecha. Los títulos y su costo salen de cost.replay."""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.ledger.entries import Entry, effective


@dataclass
class CashBalance:
    total: Decimal = Decimal(0)
    available: Decimal = Decimal(0)


def cash_balances(entries: list[Entry], as_of: date | None = None) -> dict[tuple[uuid.UUID, str], CashBalance]:
    """El total cuenta desde la operación. El disponible aparta de inmediato las salidas y suma las entradas
    hasta que liquidan, para no mostrar como libre el efectivo comprometido en una compra."""
    balances: dict[tuple[uuid.UUID, str], CashBalance] = defaultdict(CashBalance)
    for entry in effective(entries, as_of):
        net: dict[str, Decimal] = defaultdict(Decimal)
        for leg in entry.legs:
            if leg.kind == "CASH":
                net[leg.currency] += leg.amount
        for currency, amount in net.items():
            balance = balances[entry.account_id, currency]
            balance.total += amount
            if amount < 0 or as_of is None or entry.settlement_date <= as_of:
                balance.available += amount
    return dict(balances)
