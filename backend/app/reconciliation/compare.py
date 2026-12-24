"""Compara lo observado con lo calculado. Funciones puras (data-model.md de 001 y 002, Conciliación)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.fixed_income.principal import track
from app.ledger.cost import replay
from app.ledger.entries import Entry
from app.ledger.positions import cash_balances

SECURITY, CASH_TOTAL, CASH_AVAILABLE = "SECURITY", "CASH_TOTAL", "CASH_AVAILABLE"
CONTRACT, CONTRACT_UNKNOWN = "CONTRACT", "CONTRACT_UNKNOWN"
TOLERANCE = Decimal("0.01")
# Los títulos son exactos, y un contrato sin registrar siempre es una diferencia
EXACT = (SECURITY, CONTRACT_UNKNOWN)
ZERO = Decimal(0)
# Listado, contrato, moneda, o moneda y referencia de un contrato sin registrar
Subject = uuid.UUID | str | tuple[str, str]
Key = tuple[str, Subject]


@dataclass(frozen=True)
class Item:
    kind: str
    key: Subject
    observed: Decimal | None
    calculated: Decimal

    @property
    def difference(self) -> Decimal:
        """Positiva cuando la institución muestra más que el libro."""
        return (self.observed or ZERO) - self.calculated

    @property
    def matches(self) -> bool:
        return abs(self.difference) <= (ZERO if self.kind in EXACT else TOLERANCE)


def calculated_balances(entries: list[Entry], as_of: date) -> dict[Key, Decimal]:
    """Saldos de una sola cuenta a una fecha."""
    balances: dict[Key, Decimal] = {
        (SECURITY, listing_id): holding.quantity for (_, listing_id), holding in replay(entries, as_of).items()
    }
    balances |= {(CONTRACT, contract_id): state.current for contract_id, state in track(entries, as_of).items()}
    for (_, currency), cash in cash_balances(entries, as_of).items():
        balances[CASH_TOTAL, currency] = cash.total
        balances[CASH_AVAILABLE, currency] = cash.available
    return balances


def compare(observed: Mapping[Key, Decimal], calculated: Mapping[Key, Decimal]) -> list[Item]:
    items = [Item(kind, key, value, calculated.get((kind, key), ZERO)) for (kind, key), value in observed.items()]
    # Lo que el libro tiene y el usuario no capturó. El disponible es opcional
    items += [
        Item(kind, key, None, value)
        for (kind, key), value in calculated.items()
        if (kind, key) not in observed and value and kind != CASH_AVAILABLE
    ]
    return items


def status_of(items: list[Item]) -> str:
    return "balanced" if all(item.matches for item in items) else "differences"
