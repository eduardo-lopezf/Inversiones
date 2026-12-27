"""Validaciones de una orden al prepararla y al aprobarla (data-model.md de 003)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.decimals import to_cents, to_text
from app.core.errors import Problem, invalid
from app.ledger.entries import Entry
from app.trading.book import Book, Fill, Order
from app.trading.costs import cost
from app.trading.models import OrderTerms
from app.trading.schemas import Issue
from app.trading.status import IN_PROGRESS

PRACTICE_PRICE_AGE = 7
MAX_PREPARED_BY_TOKENS = 20
WORSE = Decimal("0.05")
# Dependen de la configuración o del momento, no de los datos de la orden
STATE = {"trading_paused", "real_disabled", "limits_missing", "fees_missing", "split_since", "too_many_prepared",
         "practice_reset_required"}


@dataclass(frozen=True)
class Result:
    issues: list[Issue]
    passed: list[str]

    @property
    def blocking(self) -> list[Issue]:
        return [i for i in self.issues if i.blocking]

    def raise_first(self) -> None:
        if self.blocking:
            first, *others = self.blocking
            detail = " ".join(f"{i.message}." for i in others) or None
            raise Problem(409 if first.code in STATE else 422, first.code, first.message, detail)


def _worse(side: str, price: Decimal, reference: Decimal) -> bool:
    return price > reference * (1 + WORSE) if side == "BUY" else price < reference * (1 - WORSE)


def check(book: Book, mode: str, terms: OrderTerms, approving: bool, order_id: uuid.UUID | None = None,
          by_token: bool = False, ahead: int = 0) -> Result:
    """`order_id` es la orden que se revisa, para no contar dos veces lo que ya aparta.

    `ahead` son las órdenes de la misma propuesta que se preparan antes que esta.
    """
    issues, passed = [], []

    def rule(code: str, fails: bool, message: str, blocking: bool = True) -> None:
        if fails:
            issues.append(Issue(code=code, message=message, blocking=blocking))
        else:
            passed.append(code)

    t, limits, today = terms, book.limits, book.today
    real, currency = mode == "real", t.currency
    c = cost(t.side, t.quantity, t.limit_price, t.commission_rate, t.vat_rate, t.fx_to_base)

    rule("trading_paused", book.pause.active, "El paro está activo")
    if real:
        rule("real_disabled", not book.real_enabled, "Las órdenes reales no están habilitadas")
        rule("limits_missing", limits is None, "Primero define tus límites")
    rule("fees_missing", t.account_id not in book.fees, "Falta la comisión de esta cuenta")
    if limits:
        rule("listing_not_allowed", t.listing_id not in limits.listing_ids, "Este ETF no está entre los permitidos")
        rule("order_limit", c.gross_mxn > limits.max_order_mxn,
             f"Rebasa tu máximo por orden de {to_text(limits.max_order_mxn)} MXN")
        left = limits.max_month_mxn - book.used_this_month(mode, order_id)
        rule("month_limit", c.gross_mxn > left,
             f"Rebasa tu máximo mensual: quedan {to_text(max(left, Decimal(0)))} MXN")
    if not real:
        rule("practice_reset_required", not book.account(mode, t.account_id).consistent,
             "Un movimiento real hizo imposible tu práctica. Reiníciala")
    if t.side == "BUY":
        free = book.free_cash(mode, t.account_id, currency, order_id)
        rule("insufficient_cash", c.total > free,
             f"Necesita {to_text(c.total)} {currency} y hay {to_text(free)} disponibles", approving)
    else:
        free = book.free_quantity(mode, t.account_id, t.listing_id, order_id)
        rule("insufficient_position", t.quantity > free,
             f"Necesita {to_text(t.quantity)} títulos y hay {to_text(free)} disponibles", approving)

    age = limits.max_price_age_days if limits else PRACTICE_PRICE_AGE
    price = book.prices.get(t.listing_id)
    rule("stale_price", price is None or (today - price.date).days > age,
         f"El último precio es del {price.date:%d/%m/%Y}. Actualízalo" if price
         else "No hay un precio de referencia de este ETF", approving)
    if currency == "USD":
        rule("stale_fx", (today - t.fx_date).days > age,
             f"El tipo de cambio de la orden es del {t.fx_date:%d/%m/%Y}. Actualízalo", approving)
    if approving:
        rule("split_since", book.split_since(t), "Hubo un split después de estos términos. Revisa cantidad y precio")
    elif by_token:
        waiting = [o for o in book.orders.values() if o.status == "prepared" and o.row.actor_type == "api_token"]
        rule("too_many_prepared", len(waiting) + ahead >= MAX_PREPARED_BY_TOKENS,
             f"Ya hay {MAX_PREPARED_BY_TOKENS} órdenes de Claude por revisar")
    if price and _worse(t.side, t.limit_price, price.value):
        issues.append(Issue(
            code="price_far", blocking=False,
            message=f"El precio límite es más de 5 % peor que el de referencia, {to_text(price.value)} {currency}",
        ))
    return Result(issues, passed)


# Ejecuciones contra lo aprobado


def _fill_deviations(order: Order, fills: Iterable[Fill], approved_on: date) -> list[str]:
    terms, _ = order.approved
    fills, found = list(fills), []
    for fill in fills:
        limit = to_cents(fill.quantity * terms.limit_price)
        if fill.gross > limit if terms.side == "BUY" else fill.gross < limit:
            found.append(f"El precio fue peor que el límite aprobado de {to_text(terms.limit_price)} {terms.currency}")
        if fill.trade_date < approved_on:
            found.append(f"La operación es anterior a la aprobación del {approved_on:%d/%m/%Y}")
        if fill.trade_date > terms.valid_until:
            found.append(f"La operación es posterior a la vigencia, que terminó el {terms.valid_until:%d/%m/%Y}")
        if fill.quantity != fill.quantity.to_integral_value():
            found.append("La cantidad no es un número entero de títulos")
    total = sum(f.quantity for f in fills)
    if total > terms.quantity:
        found.append(f"Se ejecutaron {to_text(total)} títulos y se aprobaron {to_text(terms.quantity)}")
    if terms.id != order.terms.id:
        found.append("Los términos cambiaron después de esta aprobación")
    return list(dict.fromkeys(found))


def deviations(book: Book, order: Order) -> list[str]:
    """Lo que ya se registró y difiere de la última versión aprobada."""
    if not order.fills or order.approved is None:
        return []
    approved_on = order.approved[1].approved_at.astimezone(book.zone).date()
    found = _fill_deviations(order, order.fills, approved_on)
    closed = order.event("CLOSED")
    if closed and any(f.recorded_at > closed.recorded_at for f in order.fills):
        found.append("La orden ya estaba cerrada cuando se registró una ejecución")
    return found


def check_fill(db: Session, order_id: uuid.UUID, entry: Entry, replaced: uuid.UUID | None = None) -> list[str]:
    """Comprueba que un movimiento sea la ejecución de esta orden y devuelve sus diferencias.

    `replaced` es el movimiento que se corrige: deja de contar como ejecutado.
    """
    book = Book(db)
    order = book.orders.get(order_id)

    def reject(message: str) -> Problem:
        return invalid({"order_id": message})

    if order is None:
        raise reject("No existe esta orden")
    if order.row.mode != "real":
        raise reject("Es una orden de práctica y no va en tu historial")
    if order.approved is None:
        raise reject("Esta orden nunca se aprobó")
    terms, approval = order.approved
    security = entry.security
    if (entry.account_id, security.listing_id, entry.type) != (terms.account_id, terms.listing_id, terms.side):
        raise reject("La orden aprobada es de otra cuenta, ETF u operación")

    if replaced:
        book.forget_fill(order, replaced)
    gross = sum(abs(leg.amount) for leg in entry.legs if leg.kind == "CASH" and leg.category == "principal")
    new = Fill(abs(security.quantity), gross, entry.fx_to_base, entry.trade_date, approval.approved_at)
    approved_on = approval.approved_at.astimezone(book.zone).date()
    found = _fill_deviations(order, [*order.fills, new], approved_on)
    if order.status not in IN_PROGRESS:
        found.append("La orden no estaba en curso")
    return found
