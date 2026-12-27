"""Ciclo de vida de una orden: preparar, cambiar, aprobar, capturar y cerrar. Aquí nada se envía a ninguna institución.

Cada cambio agrega un hecho; el estado se calcula (status.py). Los bloqueos siguen el orden de locks.py.
"""

import hashlib
import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import Listing
from app.core.decimals import to_cents, to_text
from app.core.errors import Problem, invalid, not_found
from app.identity.context import Context
from app.identity.second_factor import guarded_tx, use_code
from app.ledger.accounts import lock as lock_account
from app.ledger.models import Account
from app.trading.book import Book, Order
from app.trading.checks import Result, check, deviations
from app.trading.controls import tax_rates
from app.trading.costs import ZERO, Cost, cost
from app.trading.locks import lock_orders
from app.trading.models import OrderApproval, OrderEvent, OrderTerms, PracticeFill, TradeOrder, TradingRequest
from app.trading.rejections import audited
from app.trading.schemas import (
    ApproveInput,
    Available,
    CaptureInput,
    CloseInput,
    HistoryItem,
    OrderCost,
    OrderDetail,
    OrderInput,
    OrderOut,
    OrderPage,
    PracticeFillInput,
    SaleEstimate,
    TermsInput,
)
from app.trading.status import EDITABLE, IN_PROGRESS

MAX_VALIDITY = timedelta(days=30)

NAMES = {
    "prepared": "preparada", "approved": "aprobada", "captured": "capturada", "partial": "ejecutada en parte",
    "filled": "ejecutada", "cancelled": "cancelada", "rejected": "rechazada", "expired": "vencida",
}


def _wrong_status(order: Order, action: str) -> Problem:
    return Problem(409, "wrong_status", f"No se puede {action} una orden {NAMES[order.status]}")


# Términos


def _default_validity(today: date) -> date:
    """Hoy, o el lunes si es fin de semana."""
    return today + timedelta(days=max(0, 7 - today.weekday()) if today.weekday() >= 5 else 0)


def build_terms(ctx: Context, db: Session, book: Book, order_id: uuid.UUID, data: TermsInput) -> OrderTerms:
    listing = db.get(Listing, data.listing_id)
    if db.get(Account, data.account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    if listing is None:
        raise invalid({"listing_id": "No existe este ETF"})
    valid_until = data.valid_until or _default_validity(book.today)
    if not book.today <= valid_until <= book.today + MAX_VALIDITY:
        raise invalid({"valid_until": "Debe estar entre hoy y los próximos 30 días"})
    fees = book.fees.get(data.account_id)
    if fees is None:
        raise Problem(409, "fees_missing", "Falta la comisión de esta cuenta", "Regístrala en Reglas y límites.")
    fx = {}
    if listing.currency == "USD":
        rate = book.rate
        if rate is None:
            raise Problem(422, "stale_fx", "No hay un tipo de cambio registrado", "Captúralo en Cuentas y ETF.")
        fx = {"fx_to_base": rate.value, "fx_date": rate.date, "fx_source": rate.source}
    return OrderTerms(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, order_id=order_id, account_id=data.account_id,
        listing_id=listing.id, listing=listing, side=data.side, quantity=data.quantity, limit_price=data.limit_price,
        currency=listing.currency, commission_rate=fees.commission_rate, vat_rate=fees.vat_rate,
        valid_until=valid_until, recorded_by_type="api_token" if ctx.token_id else "user",
        recorded_by=ctx.token_id or ctx.user_id, **fx,
    )


# Consulta


def cost_out(t: OrderTerms, c: Cost) -> OrderCost:
    return OrderCost(
        currency=t.currency, gross=c.gross, commission=c.commission, vat=c.vat, total=c.total,
        gross_mxn=c.gross_mxn, fx_to_base=t.fx_to_base, fx_date=t.fx_date, fx_source=t.fx_source,
    )


@dataclass
class View:
    """Lo que comparten todas las órdenes de una respuesta."""

    book: Book

    def __post_init__(self) -> None:
        self.rates = tax_rates(self.book.db, self.book.workspace.tax_country)

    def sale(self, mode: str, t: OrderTerms, pending: Decimal) -> SaleEstimate | None:
        book = self.book
        if t.side != "SELL" or not pending:
            return None
        holding = book.holding(mode, t.account_id, t.listing_id)
        gain = None
        if holding.cost is not None and holding.quantity >= pending:
            net = cost("SELL", pending, t.limit_price, t.commission_rate, t.vat_rate).total
            gain = to_cents(net - holding.cost * pending / holding.quantity)
        rate = next((r for r in self.rates if r.listing_id == t.listing_id and r.valid_from <= book.today), None)
        return SaleEstimate(
            currency=t.currency, gain=gain,
            tax=to_cents(max(gain, ZERO) * rate.rate) if rate and gain is not None else None,
            tax_rate=rate and rate.rate, tax_country=rate and rate.country, tax_source=rate and rate.source,
            tax_valid_from=rate and rate.valid_from,
        )

    def _available_after(self, order: Order) -> Available:
        t, mode, id_ = order.terms, order.row.mode, order.row.id
        cash = self.book.free_cash(mode, t.account_id, t.currency, id_)
        quantity = self.book.free_quantity(mode, t.account_id, t.listing_id, id_)
        if order.pending:
            total = cost(t.side, order.pending, t.limit_price, t.commission_rate, t.vat_rate).total
            sign = 1 if t.side == "BUY" else -1
            cash, quantity = cash - sign * total, quantity + sign * order.pending
        return Available(cash=cash, quantity=quantity)

    def order(self, order: Order) -> dict:
        row, t, book = order.row, order.terms, self.book
        open_ = order.status in EDITABLE
        result = check(book, row.mode, t, True, row.id) if open_ else Result([], [])
        reserved = order.reserved
        c = cost(t.side, t.quantity, t.limit_price, t.commission_rate, t.vat_rate, t.fx_to_base)
        approval = order.approval if open_ else order.approved and order.approved[1]
        return {
            "id": row.id, "terms_id": t.id, "mode": row.mode, "status": order.status,
            "needs_confirmation": order.needs_confirmation, "account_id": t.account_id, "listing_id": t.listing_id,
            "ticker": t.listing.ticker, "market": t.listing.market, "side": t.side, "quantity": t.quantity,
            "limit_price": t.limit_price, "currency": t.currency, "valid_until": t.valid_until,
            "cost": cost_out(t, c),
            "sale_estimate": self.sale(row.mode, t, order.pending),
            "reserved_cash": reserved.cash, "reserved_quantity": reserved.quantity,
            "available_after": self._available_after(order), "filled_quantity": order.filled,
            "pending_quantity": max(order.pending, ZERO),
            "transaction_ids": [f.transaction_id for f in order.fills if f.transaction_id],
            "deviations": deviations(book, order), "issues": result.issues,
            "can_capture": order.status == "approved" and not result.blocking,
            "approved_at": approval and approval.approved_at, "prepared_by": row.actor_type,
            "prepared_at": row.recorded_at, "proposal_id": row.proposal_id, "proposal_kind": order.proposal_kind,
            "passed_checks": result.passed, "rationale": row.rationale,
        }


def _history(order: Order) -> list[HistoryItem]:
    items = [
        HistoryItem(kind="TERMS" if n else "PREPARED", at=t.recorded_at, terms_id=t.id)
        for n, t in enumerate(order.versions)
    ]
    items += [HistoryItem(kind="APPROVED", at=a.approved_at, terms_id=a.terms_id) for a in order.approvals]
    items += [HistoryItem(kind=e.kind, at=e.recorded_at, terms_id=None) for e in order.events]
    return sorted(items, key=lambda i: i.at)


def _find(book: Book, order_id: uuid.UUID) -> Order:
    if order_id not in book.orders:
        raise not_found("la orden")
    return book.orders[order_id]


def _detail(db: Session, order_id: uuid.UUID) -> OrderDetail:
    # Lo recién agregado tiene horas que puso la base
    db.flush()
    db.expire_all()
    book = Book(db)
    order = _find(book, order_id)
    return OrderDetail(**View(book).order(order), history=_history(order))


def get(ctx: Context, order_id: uuid.UUID) -> OrderDetail:
    with ctx.tx() as db:
        return _detail(db, order_id)


def page(ctx: Context, mode: str | None, status: str | None, account_id: uuid.UUID | None, cursor: str | None,
         limit: int) -> OrderPage:
    with ctx.tx() as db:
        book = Book(db)
        orders = [
            o for o in book.orders.values()
            if (mode is None or o.row.mode == mode) and (status is None or o.status == status)
            and (account_id is None or o.terms.account_id == account_id)
        ]
        if cursor:
            # La última orden que se mostró; puede haber cambiado de estado y ya no cumplir el filtro
            last = next((o.row for o in book.orders.values() if str(o.row.id) == cursor), None)
            if last is None:
                raise invalid({"cursor": "Valor no válido"})
            orders = [o for o in orders if (o.row.recorded_at, last.id) < (last.recorded_at, o.row.id)]
        shown, view = orders[:limit], View(book)
        return OrderPage(
            items=[OrderOut(**view.order(o)) for o in shown],
            next_cursor=str(shown[-1].row.id) if len(orders) > limit else None,
        )


# Cambios


def digest_of(data: BaseModel) -> str:
    content = data.model_dump(mode="json", exclude={"request_id"})
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def find_request(db: Session, ctx: Context, request_id: str, digest: str) -> TradingRequest | None:
    """La misma petición, si ya se atendió. Con otros datos, o de otro tipo, es un error."""
    previous = db.get(TradingRequest, (ctx.workspace_id, request_id))
    if previous and previous.request_hash != digest:
        raise Problem(
            409, "request_reused", "Este identificador ya se usó con otros datos",
            "Usa uno nuevo para una petición distinta.",
        )
    return previous


def add_order(ctx: Context, db: Session, mode: str, terms: OrderTerms, rationale: str | None,
              proposal_id: uuid.UUID | None = None) -> None:
    db.add(TradeOrder(
        id=terms.order_id, workspace_id=ctx.workspace_id, mode=mode, proposal_id=proposal_id,
        actor_type="api_token" if ctx.token_id else "user", actor_id=ctx.token_id or ctx.user_id,
        rationale=rationale or None,
    ))
    db.flush()
    db.add(terms)
    audit.record(db, ctx, "order.prepare", terms.order_id)


def prepare(ctx: Context, data: OrderInput) -> OrderDetail:
    with audited(ctx, "order.prepare"), ctx.tx() as db:
        lock_orders(db, ctx.workspace_id)
        digest = digest_of(data)
        if previous := find_request(db, ctx, data.request_id, digest):
            return _detail(db, previous.order_id)
        order_id = uuid.uuid4()
        book = Book(db)
        terms = build_terms(ctx, db, book, order_id, data)
        lock_account(db, terms.account_id)
        check(book, data.mode, terms, False, by_token=ctx.token_id is not None).raise_first()
        add_order(ctx, db, data.mode, terms, data.rationale)
        db.add(TradingRequest(
            workspace_id=ctx.workspace_id, request_id=data.request_id, request_hash=digest, order_id=order_id,
        ))
        return _detail(db, order_id)


@contextmanager
def _changing(ctx: Context, action: str, order_id: uuid.UUID) -> Iterator[tuple[Session, Book, Order]]:
    """La orden, con ella y su cuenta bloqueadas. Solo una aprobación usa un código, pero todas pueden revertirse."""
    with audited(ctx, action, order_id), guarded_tx(ctx) as db:
        lock_orders(db, ctx.workspace_id)
        book = Book(db)
        order = _find(book, order_id)
        lock_account(db, order.terms.account_id)
        yield db, book, order


def _check_seen(order: Order, terms_id: uuid.UUID) -> None:
    if order.terms.id != terms_id:
        raise Problem(409, "terms_changed", "La orden cambió después de que la abriste", "Revísala de nuevo.")


def change_terms(ctx: Context, order_id: uuid.UUID, data: TermsInput) -> OrderDetail:
    with _changing(ctx, "order.terms", order_id) as (db, book, order):
        if order.status not in EDITABLE:
            raise _wrong_status(order, "cambiar")
        terms = build_terms(ctx, db, book, order_id, data)
        lock_account(db, terms.account_id)
        check(book, order.row.mode, terms, False, order_id).raise_first()
        db.add(terms)
        audit.record(db, ctx, "order.terms", order_id)
        return _detail(db, order_id)


def approve(ctx: Context, order_id: uuid.UUID, data: ApproveInput) -> OrderDetail:
    with _changing(ctx, "order.approve", order_id) as (db, book, order):
        _check_seen(order, data.terms_id)
        if order.status == "approved":
            return _detail(db, order_id)
        if order.status != "prepared":
            raise _wrong_status(order, "aprobar")
        check(book, order.row.mode, order.terms, True, order_id).raise_first()
        # Al final: si algo más falla, el código no se gasta
        used = use_code(db, ctx, data.code)
        db.add(OrderApproval(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, order_id=order_id, terms_id=order.terms.id,
            approved_by=ctx.user_id, second_factor_id=used.factor_id, totp_step=used.step,
        ))
        audit.record(db, ctx, "order.approve", order_id)
        return _detail(db, order_id)


def _add_event(ctx: Context, db: Session, order_id: uuid.UUID, kind: str, outcome: str | None = None) -> None:
    db.add(OrderEvent(id=uuid.uuid4(), workspace_id=ctx.workspace_id, order_id=order_id, kind=kind, outcome=outcome,
                      recorded_by=ctx.user_id))


def capture(ctx: Context, order_id: uuid.UUID, data: CaptureInput) -> OrderDetail:
    with _changing(ctx, "order.capture", order_id) as (db, book, order):
        _check_seen(order, data.terms_id)
        if order.status == "captured":
            return _detail(db, order_id)
        if order.status != "approved":
            raise _wrong_status(order, "capturar")
        check(book, order.row.mode, order.terms, True, order_id).raise_first()
        _add_event(ctx, db, order_id, "CAPTURED")
        audit.record(db, ctx, "order.capture", order_id)
        return _detail(db, order_id)


def close(ctx: Context, order_id: uuid.UUID, data: CloseInput) -> OrderDetail:
    with _changing(ctx, "order.close", order_id) as (db, _, order):
        closed = order.event("CLOSED")
        if closed and closed.outcome == data.outcome:
            return _detail(db, order_id)
        if closed or order.status not in EDITABLE | IN_PROGRESS:
            raise _wrong_status(order, "cerrar")
        _add_event(ctx, db, order_id, "CLOSED", data.outcome)
        audit.record(db, ctx, "order.close", order_id)
        return _detail(db, order_id)


def practice_fill(ctx: Context, order_id: uuid.UUID, data: PracticeFillInput) -> OrderDetail:
    with _changing(ctx, "order.practice_fill", order_id) as (db, book, order):
        t = order.terms
        if order.row.mode != "practice":
            raise Problem(409, "not_practice", "Solo las órdenes de práctica se pueden simular",
                          "Registra la ejecución real en Capturar.")
        if order.status not in ("captured", "partial"):
            raise _wrong_status(order, "simular la ejecución de")
        if data.quantity > order.pending:
            raise invalid({"quantity": f"Solo quedan {to_text(order.pending)} títulos por ejecutar"})
        if data.price > t.limit_price if t.side == "BUY" else data.price < t.limit_price:
            raise invalid({"price": "Una orden con precio límite no se ejecuta a un precio peor"})
        c = cost(t.side, data.quantity, data.price, t.commission_rate, t.vat_rate)
        db.add(PracticeFill(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, order_id=order_id, quantity=data.quantity,
            price=data.price, fee=c.commission, vat=c.vat, trade_date=book.today, recorded_by=ctx.user_id,
        ))
        audit.record(db, ctx, "order.practice_fill", order_id)
        db.flush()
        if not Book(db).account("practice", t.account_id).consistent:
            raise Problem(409, "practice_reset_required", "Un movimiento real hizo imposible tu práctica. Reiníciala")
        return _detail(db, order_id)
