"""Movimientos como valores en memoria, sin base de datos."""

import dataclasses
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Self


@dataclass(frozen=True)
class Leg:
    kind: str
    category: str
    listing_id: uuid.UUID | None = None
    quantity: Decimal | None = None
    currency: str | None = None
    amount: Decimal | None = None
    cost_amount: Decimal | None = None


@dataclass(frozen=True)
class Entry:
    account_id: uuid.UUID
    type: str
    trade_date: date
    settlement_date: date
    legs: tuple[Leg, ...]
    fx_to_base: Decimal | None = None
    fx_date: date | None = None
    fx_source: str | None = None
    split_from: Decimal | None = None
    split_to: Decimal | None = None
    reverses_id: uuid.UUID | None = None
    note: str | None = None
    contract_id: uuid.UUID | None = None
    # Fecha programada que cubre un pago
    scheduled_date: date | None = None
    # Orden que se ejecutó
    order_id: uuid.UUID | None = None
    id: uuid.UUID | None = None
    sequence: int = 0

    def stored(self, id: uuid.UUID, sequence: int) -> Self:
        return dataclasses.replace(self, id=id, sequence=sequence)

    @property
    def security(self) -> Leg | None:
        return next((leg for leg in self.legs if leg.kind == "SECURITY"), None)


def effective(entries: list[Entry], as_of: date | None = None) -> list[Entry]:
    """Movimientos vigentes en orden. Una reversa y su original se excluyen; ambos tienen la misma fecha.

    En un mismo día van primero los saldos iniciales, después los splits y contrataciones, y al final las operaciones.
    """
    reversed_ids = {e.reverses_id for e in entries if e.reverses_id}
    kept = [
        e for e in entries
        if e.type != "REVERSAL" and e.id not in reversed_ids and (as_of is None or e.trade_date <= as_of)
    ]
    rank = {"OPENING": 0, "SPLIT": 1, "PLACEMENT": 1}
    return sorted(kept, key=lambda e: (e.trade_date, rank.get(e.type, 2), e.sequence))
