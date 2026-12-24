"""Calendario de pagos: lo programado en un periodo y, siempre aparte, lo vencido sin registrar (FR-015 de 002)."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.errors import invalid
from app.fixed_income import contracts
from app.fixed_income.schemas import CURRENCY, CalendarItem, CalendarOut, CalendarTotals
from app.identity.workspace import today

ZERO = Decimal(0)


def check_period(start: date, end: date) -> None:
    if start > end:
        raise invalid({"to": "Debe ser igual o posterior a la fecha inicial"})


def _pending(items: Iterable[CalendarItem]) -> tuple[CalendarTotals, list[str]]:
    """Lo que falta cobrar. Si falta la tasa de un año, la retención y el neto también faltan."""
    principal, gross, withholding, missing = ZERO, ZERO, ZERO, set()
    for item in items:
        if item.status not in ("overdue", "expected"):
            continue
        principal += item.principal
        if item.paid and item.paid.gross:
            # Ya se registró su interés: solo falta el capital
            continue
        gross += item.estimate.gross
        withholding += item.estimate.withholding or ZERO
        missing |= item.estimate.missing
    if missing:
        totals = CalendarTotals(principal=principal, gross=gross, withholding=None, net=None)
    else:
        totals = CalendarTotals(principal=principal, gross=gross, withholding=withholding, net=gross - withholding)
    return totals, [str(year) for year in sorted(missing)]


def payment_calendar(db: Session, start: date, end: date, as_of: date | None = None) -> CalendarOut:
    check_period(start, end)
    dates = [
        CalendarItem(contract_id=c.id, alias=c.alias, product=c.product, account_id=c.account_id, **dict(item))
        for c in contracts.every(db, as_of or today(db)) for item in c.schedule
    ]
    dates.sort(key=lambda i: (i.scheduled_date, i.alias.lower(), str(i.contract_id)))
    overdue = [i for i in dates if i.status == "overdue"]
    items = [i for i in dates if i.status not in ("overdue", "cancelled") and start <= i.scheduled_date <= end]
    totals, missing = _pending([*overdue, *items])
    return CalendarOut(
        date_from=start, date_to=end, currency=CURRENCY, overdue=overdue, items=items, totals=totals, missing=missing
    )
