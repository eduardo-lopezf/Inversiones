"""Intereses y retenciones registrados, según la fecha real de pago (FR-016 de 002)."""

import csv
import io
import uuid
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.decimals import to_text
from app.fixed_income import terms
from app.fixed_income.calendar import check_period
from app.fixed_income.contracts import to_payment
from app.fixed_income.schedule import Payment
from app.fixed_income.schemas import CURRENCY, InterestAmounts, InterestItem, InterestOut, InterestYear
from app.ledger import accounts
from app.ledger.entries import effective
from app.ledger.export import safe
from app.ledger.queries import load_entries

COLUMNS = [
    "movimiento_id", "fecha_pago", "fecha_programada", "cuenta", "contrato", "producto", "bruto", "retencion", "neto",
    "moneda",
]


@dataclass(frozen=True)
class Received:
    account_id: uuid.UUID
    contract_id: uuid.UUID
    payment: Payment

    @property
    def year(self) -> int:
        return self.payment.trade_date.year


def received(db: Session, start: date | None = None, end: date | None = None) -> list[Received]:
    """Pagos vigentes con interés o retención. Una devolución de solo capital no cuenta."""
    entries = effective(load_entries(db, types=("INTEREST", "REDEMPTION", "REVERSAL")), end)
    found = [
        Received(e.account_id, e.contract_id, to_payment(e))
        for e in entries if e.type != "REVERSAL" and (start is None or e.trade_date >= start)
    ]
    return [r for r in found if r.payment.gross or r.payment.withholding]


def add_up[K: Hashable](items: Iterable[Received], key: Callable[[Received], K]) -> dict[K, InterestAmounts]:
    sums: dict[K, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for item in items:
        amounts = sums[key(item)]
        amounts[0] += item.payment.gross
        amounts[1] += item.payment.withholding
    return {k: InterestAmounts.of(gross, withholding) for k, (gross, withholding) in sums.items()}


def summary(db: Session, start: date, end: date) -> InterestOut:
    """Primero el año más reciente."""
    check_period(start, end)
    found = received(db, start, end)
    known = terms.current(db, {r.contract_id for r in found})
    items = [
        InterestItem(contract_id=i, alias=known[i].alias, product=known[i].product, year=year, **dict(amounts))
        for (i, year), amounts in add_up(found, lambda r: (r.contract_id, r.year)).items()
    ]
    years = add_up(found, lambda r: r.year)
    return InterestOut(
        date_from=start, date_to=end, currency=CURRENCY,
        items=sorted(items, key=lambda i: (-i.year, i.alias.lower(), str(i.contract_id))),
        years=[InterestYear(year=year, **dict(years[year])) for year in sorted(years, reverse=True)],
        total=add_up(found, lambda r: None).get(None, InterestAmounts.of(Decimal(0), Decimal(0))),
    )


def to_csv(db: Session, start: date, end: date) -> str:
    check_period(start, end)
    found = received(db, start, end)
    known = terms.current(db, {r.contract_id for r in found})
    aliases = {a.id: a.alias for a in accounts.every(db)}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for r in found:
        contract, p = known[r.contract_id], r.payment
        writer.writerow([
            p.id, p.trade_date, p.scheduled_date, safe(aliases[r.account_id]), safe(contract.alias), contract.product,
            to_text(p.gross), to_text(p.withholding), to_text(p.gross - p.withholding), contract.currency,
        ])
    # La marca inicial hace que Excel reconozca los acentos
    return "\ufeff" + out.getvalue()
