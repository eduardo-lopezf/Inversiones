"""Fechas e importes estimados de un contrato. Funciones puras (research.md R3 y R4 de 002).

Una estimación nunca se registra por sí sola: lo pagado siempre viene del documento de la institución.
"""

import calendar
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.decimals import CONTEXT, to_cents

ZERO = Decimal(0)
MAX_DATES = 120
# Capital que entra o sale en una fecha, en orden
Changes = list[tuple[date, Decimal]]


@dataclass(frozen=True)
class Terms:
    annual_rate: Decimal
    start_date: date
    payment_dates: tuple[date, ...]
    interest_basis: int = 360
    withholding_basis: int = 365

    @property
    def maturity(self) -> date:
        return self.payment_dates[-1]


@dataclass(frozen=True)
class Estimate:
    gross: Decimal
    # Nulos si falta la tasa de algún año del periodo
    withholding: Decimal | None
    net: Decimal | None
    missing: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Payment:
    """Un movimiento de pago vigente."""

    trade_date: date
    scheduled_date: date | None
    principal: Decimal = ZERO
    gross: Decimal = ZERO
    withholding: Decimal = ZERO
    id: uuid.UUID | None = None


@dataclass(frozen=True)
class Paid:
    paid_on: date
    principal: Decimal
    gross: Decimal
    withholding: Decimal
    gross_difference: Decimal | None
    withholding_difference: Decimal | None

    @property
    def net(self) -> Decimal:
        return self.gross - self.withholding


@dataclass(frozen=True)
class Scheduled:
    scheduled_date: date
    status: str
    is_maturity: bool
    principal: Decimal
    estimate: Estimate | None
    paid: Paid | None


@dataclass(frozen=True)
class Plan:
    items: list[Scheduled]
    accrued: Decimal
    missing: list[int]


def propose_dates(product: str, start: date, maturity: date) -> list[date]:
    """Un PRLV paga al vencer. Un CEDE, el mismo día de cada mes o el último si el mes es más corto."""
    dates: list[date] = []
    year, month = start.year, start.month
    while product == "CEDE" and len(dates) < MAX_DATES:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        if year > date.max.year:
            break
        day = date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
        if day >= maturity:
            break
        dates.append(day)
    return [*dates, maturity]


def _principal_days(start: date, end: date, changes: Changes) -> dict[int, Decimal]:
    """Suma del capital de cada día en [start, end), por año. Un cambio cuenta desde su fecha."""
    cuts = {start, end} | {day for day, _ in changes if start < day < end}
    cuts |= {date(year, 1, 1) for year in range(start.year + 1, end.year + 1)}
    points = sorted(cut for cut in cuts if start <= cut <= end)
    totals: dict[int, Decimal] = defaultdict(Decimal)
    for begin, until in zip(points, points[1:], strict=False):
        principal = sum((amount for day, amount in changes if day <= begin), ZERO)
        if principal:
            totals[begin.year] += principal * (until - begin).days
    return totals


def estimate(terms: Terms, start: date, end: date, changes: Changes, rates: Mapping[int, Decimal]) -> Estimate:
    """Importes del periodo que empieza en `start`, incluido, y termina en `end`, excluido."""
    totals = _principal_days(start, end, changes)

    def portion(total: Decimal, basis: int) -> Decimal:
        # Se redondea una sola vez, al final de cada importe
        return to_cents(CONTEXT.divide(total, Decimal(basis)))

    gross = portion(CONTEXT.multiply(sum(totals.values(), ZERO), terms.annual_rate), terms.interest_basis)
    missing = frozenset(year for year in totals if year not in rates)
    if missing:
        return Estimate(gross, None, None, missing)
    withholding = portion(
        sum((CONTEXT.multiply(total, rates[year]) for year, total in totals.items()), ZERO), terms.withholding_basis
    )
    return Estimate(gross, withholding, gross - withholding)


def _paid(payments: list[Payment], expected: Estimate) -> Paid | None:
    if not payments:
        return None
    gross = sum((p.gross for p in payments), ZERO)
    withholding = sum((p.withholding for p in payments), ZERO)
    return Paid(
        paid_on=max(p.trade_date for p in payments), principal=sum((p.principal for p in payments), ZERO),
        gross=gross, withholding=withholding, gross_difference=gross - expected.gross,
        withholding_difference=None if expected.withholding is None else withholding - expected.withholding,
    )


def plan(
    terms: Terms, changes: Changes, opened_on: date | None, payments: Iterable[Payment],
    rates: Mapping[int, Decimal], as_of: date,
) -> Plan:
    """Calendario a una fecha. `changes` y `payments` solo deben incluir lo ocurrido hasta entonces."""
    if opened_on:
        # La institución paga el periodo completo, no solo los días posteriores al corte
        changes = [(min(terms.start_date, opened_on), changes[0][1]), *changes[1:]]
    principal = sum((amount for _, amount in changes), ZERO)
    by_date: dict[date | None, list[Payment]] = defaultdict(list)
    for payment in payments:
        by_date[payment.scheduled_date].append(payment)

    items, missing, previous, accrued_from = [], set(), terms.start_date, terms.start_date
    for day in terms.payment_dates:
        is_maturity = day == terms.maturity
        expected = estimate(terms, previous, day, changes, rates)
        paid = _paid(by_date[day], expected)
        if opened_on and day <= opened_on:
            status = "before_opening"
        elif paid and not (is_maturity and principal):
            status = "paid"
        elif not sum((amount for changed, amount in changes if changed < day), ZERO):
            status = "cancelled"
        else:
            status = "overdue" if day < as_of else "expected"
        due = status in ("paid", "overdue", "expected")
        if due:
            missing |= expected.missing
        items.append(
            Scheduled(
                scheduled_date=day, status=status, is_maturity=is_maturity, estimate=expected if due else None,
                principal=principal if is_maturity and status in ("overdue", "expected") else ZERO, paid=paid,
            )
        )
        previous = day
        if day <= as_of:
            accrued_from = day

    accrued = ZERO
    if accrued_from < as_of < terms.maturity:
        accrued = estimate(terms, accrued_from, as_of, changes, rates).gross
    return Plan(items, accrued, sorted(missing))
