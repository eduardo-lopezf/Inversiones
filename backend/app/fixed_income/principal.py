"""Capital de cada contrato a una fecha, calculado desde el libro. Función pura (data-model.md de 002, invariantes)."""

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.ledger.entries import Entry, effective

STARTS = ("PLACEMENT", "OPENING")


class ContractError(Exception):
    def __init__(self, contract_id: uuid.UUID, day: date):
        super().__init__(f"{contract_id} {day}")
        self.contract_id, self.day = contract_id, day


class NotStarted(ContractError):
    """Un pago anterior a la contratación o al corte."""


class AlreadyStarted(ContractError):
    """Un contrato tiene una sola contratación o un solo corte."""


class InsufficientPrincipal(ContractError):
    def __init__(self, contract_id: uuid.UUID, day: date, available: Decimal, requested: Decimal):
        super().__init__(contract_id, day)
        self.available, self.requested = available, requested


@dataclass
class Principal:
    initial: Decimal
    # Fecha de corte, si el contrato se registró cuando ya había iniciado
    opened_on: date | None
    changes: list[tuple[date, Decimal]] = field(default_factory=list)

    @property
    def current(self) -> Decimal:
        return sum((amount for _, amount in self.changes), Decimal(0))


def track(entries: list[Entry], as_of: date | None = None) -> dict[uuid.UUID, Principal]:
    """Un contrato revertido por completo no aparece."""
    contracts: dict[uuid.UUID, Principal] = {}
    for entry in effective(entries, as_of):
        if entry.contract_id is None:
            continue
        state = contracts.get(entry.contract_id)
        change = sum((leg.amount for leg in entry.legs if leg.kind == "CONTRACT"), Decimal(0))
        if entry.type in STARTS:
            if state:
                raise AlreadyStarted(entry.contract_id, entry.trade_date)
            opened_on = entry.trade_date if entry.type == "OPENING" else None
            state = contracts[entry.contract_id] = Principal(change, opened_on)
        elif state is None:
            raise NotStarted(entry.contract_id, entry.trade_date)
        elif state.current + change < 0:
            raise InsufficientPrincipal(entry.contract_id, entry.trade_date, state.current, -change)
        if change:
            state.changes.append((entry.trade_date, change))
    return contracts
