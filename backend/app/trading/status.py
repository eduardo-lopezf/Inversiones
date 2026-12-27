"""Estado de una orden a partir de hechos que solo se agregan (003, research.md R2). Funciones puras."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

IN_PROGRESS = {"approved", "captured", "partial"}
EDITABLE = {"prepared", "approved"}


@dataclass(frozen=True)
class Approval:
    terms_id: uuid.UUID
    approved_at: datetime


@dataclass(frozen=True)
class Facts:
    terms_id: uuid.UUID
    quantity: Decimal
    valid_until: date
    filled: Decimal = Decimal(0)
    approvals: tuple[Approval, ...] = ()
    captured: bool = False
    # Resultado con el que se cerró
    closed: str | None = None


@dataclass(frozen=True)
class Pause:
    active: bool = False
    # El último paro, aunque ya se haya quitado
    last_at: datetime | None = None


def valid_approval(facts: Facts, today: date, pause: Pause) -> Approval | None:
    """Vale solo para los términos vigentes, dentro del plazo, sin paro y sin un paro posterior a ella."""
    if pause.active or today > facts.valid_until:
        return None
    return latest(
        a for a in facts.approvals
        if a.terms_id == facts.terms_id and (pause.last_at is None or a.approved_at > pause.last_at)
    )


def latest(approvals: Iterable[Approval]) -> Approval | None:
    return max(approvals, key=lambda a: a.approved_at, default=None)


def status_of(facts: Facts, today: date, pause: Pause) -> str:
    """El orden de las condiciones es el de data-model.md."""
    if facts.filled >= facts.quantity:
        return "filled"
    if facts.closed:
        return facts.closed
    if facts.filled > 0:
        return "partial"
    if facts.captured:
        return "captured"
    if today > facts.valid_until:
        return "expired"
    return "approved" if valid_approval(facts, today, pause) else "prepared"


def needs_confirmation(status: str, facts: Facts, today: date, pause: Pause, split_since: bool) -> bool:
    """Ya está en la institución y algo cambió: solo el usuario sabe qué pasó con ella."""
    return status in ("captured", "partial") and (today > facts.valid_until or pause.active or split_since)
