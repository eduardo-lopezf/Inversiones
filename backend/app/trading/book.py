"""Todas las órdenes del espacio en memoria, con su estado calculado y lo que apartan."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import cached_property
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.identity.models import Workspace
from app.ledger.cost import Holding, replay
from app.ledger.models import Transaction, TransactionLeg
from app.ledger.positions import CashBalance, cash_balances
from app.ledger.queries import load_entries
from app.market_data.service import latest_prices, latest_rate
from app.trading.costs import ZERO, Reserve, in_mxn, reserve
from app.trading.models import (
    OrderApproval,
    OrderEvent,
    OrderProposal,
    OrderTerms,
    PracticeFill,
    TradeOrder,
    TradingControl,
    TradingFees,
    TradingLimits,
)
from app.trading.practice import with_practice
from app.trading.status import (
    EDITABLE,
    IN_PROGRESS,
    Approval,
    Facts,
    Pause,
    latest,
    needs_confirmation,
    status_of,
    valid_approval,
)


@dataclass(frozen=True)
class Fill:
    quantity: Decimal
    gross: Decimal
    fx_to_base: Decimal | None
    trade_date: date
    recorded_at: datetime
    # Nulo en la práctica
    transaction_id: uuid.UUID | None = None


@dataclass
class Order:
    row: TradeOrder
    versions: list[OrderTerms]
    approvals: list[OrderApproval] = field(default_factory=list)
    events: list[OrderEvent] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    proposal_kind: str | None = None
    # Se completan en Book
    status: str = "prepared"
    approval: Approval | None = None
    needs_confirmation: bool = False
    reserved: Reserve = field(default_factory=Reserve)

    @property
    def terms(self) -> OrderTerms:
        return self.versions[-1]

    def event(self, kind: str) -> OrderEvent | None:
        return next((e for e in self.events if e.kind == kind), None)

    @property
    def facts(self) -> Facts:
        closed = self.event("CLOSED")
        return Facts(
            self.terms.id, self.terms.quantity, self.terms.valid_until, self.filled,
            tuple(Approval(a.terms_id, a.approved_at) for a in self.approvals),
            self.event("CAPTURED") is not None, closed and closed.outcome,
        )

    @property
    def filled(self) -> Decimal:
        return sum((f.quantity for f in self.fills), ZERO)

    @property
    def pending(self) -> Decimal:
        """Lo que todavía se puede ejecutar: cero si ya terminó."""
        return self.terms.quantity - self.filled if self.status in IN_PROGRESS | EDITABLE else ZERO

    @property
    def approved(self) -> tuple[OrderTerms, Approval] | None:
        """La última versión aprobada, aunque su aprobación ya no valga."""
        last = latest(self.facts.approvals)
        return last and (next(t for t in self.versions if t.id == last.terms_id), last)


@dataclass(frozen=True)
class AccountState:
    holdings: dict
    cash: dict
    consistent: bool = True


def _grouped(rows: Iterable, key: str = "order_id") -> dict[uuid.UUID, list]:
    groups = defaultdict(list)
    for row in rows:
        groups[getattr(row, key)].append(row)
    return groups


def _real_fills(db: Session) -> dict[uuid.UUID, list[Fill]]:
    t, x, reversal = Transaction, TransactionLeg, aliased(Transaction)
    query = (
        select(
            t.order_id, t.id, t.fx_to_base, t.trade_date, t.recorded_at,
            func.sum(func.abs(x.quantity)), func.sum(func.abs(x.amount)),
        )
        .join(x, x.transaction_id == t.id)
        .where(
            t.order_id.is_not(None), t.type != "REVERSAL", x.category == "principal",
            ~select(reversal.id).where(reversal.reverses_id == t.id).exists(),
        )
        .group_by(t.order_id, t.id, t.fx_to_base, t.trade_date, t.recorded_at, t.sequence)
        .order_by(t.trade_date, t.sequence)
    )
    found = defaultdict(list)
    for order_id, id_, rate, day, recorded_at, quantity, gross in db.execute(query):
        found[order_id].append(Fill(quantity, gross, rate, day, recorded_at, id_))
    return found


def _last_splits(db: Session) -> dict[uuid.UUID, datetime]:
    """Cuándo se registró el último split vigente de cada listado."""
    t, x, reversal = Transaction, TransactionLeg, aliased(Transaction)
    query = (
        select(x.listing_id, func.max(t.recorded_at)).join(x, x.transaction_id == t.id)
        .where(t.type == "SPLIT", ~select(reversal.id).where(reversal.reverses_id == t.id).exists())
        .group_by(x.listing_id)
    )
    return {listing_id: moment for listing_id, moment in db.execute(query)}


class Book:
    def __init__(self, db: Session):
        self.db = db
        self.workspace = db.scalars(select(Workspace)).one()
        self.zone = ZoneInfo(self.workspace.timezone)
        self.today = datetime.now(UTC).astimezone(self.zone).date()

        query = select(TradingControl.kind, func.max(TradingControl.recorded_at)).group_by(TradingControl.kind)
        last = {kind: moment for kind, moment in db.execute(query)}
        paused_at, resumed_at = last.get("PAUSE"), last.get("RESUME")
        self.pause = Pause(paused_at is not None and (resumed_at is None or paused_at > resumed_at), paused_at)
        self.real_enabled = "ENABLE_REAL" in last
        self.practice_since: datetime | None = last.get("PRACTICE_RESET")
        self.limits = db.scalars(select(TradingLimits).order_by(TradingLimits.recorded_at.desc()).limit(1)).first()
        # La última de cada cuenta queda al final
        self.fees = {f.account_id: f for f in db.scalars(select(TradingFees).order_by(TradingFees.recorded_at))}
        self._load_orders()
        self._accounts: dict[tuple[str, uuid.UUID], AccountState] = {}
        self._entries: dict[uuid.UUID, list] = {}

    def _load_orders(self) -> None:
        db = self.db
        versions = _grouped(db.scalars(select(OrderTerms).order_by(OrderTerms.recorded_at)))
        approvals = _grouped(db.scalars(select(OrderApproval)))
        events = _grouped(db.scalars(select(OrderEvent)))
        self._practice_fills = _grouped(db.scalars(select(PracticeFill).order_by(PracticeFill.recorded_at)))
        real, self.splits = _real_fills(db), _last_splits(db)
        kinds = {id_: kind for id_, kind in db.execute(select(OrderProposal.id, OrderProposal.kind))}
        self.orders: dict[uuid.UUID, Order] = {}
        for row in db.scalars(select(TradeOrder).order_by(TradeOrder.recorded_at.desc(), TradeOrder.id)):
            order = Order(row, versions[row.id], approvals[row.id], events[row.id], real.get(row.id, []),
                          kinds.get(row.proposal_id))
            if row.mode == "practice":
                rate = order.terms.fx_to_base
                order.fills = [
                    Fill(f.quantity, in_mxn(f.quantity * f.price, None), rate, f.trade_date, f.recorded_at)
                    for f in self._practice_fills[row.id]
                ]
            self._evaluate(order)
            self.orders[row.id] = order

    def _evaluate(self, order: Order) -> None:
        facts = order.facts
        order.status = status_of(facts, self.today, self.pause)
        order.approval = valid_approval(facts, self.today, self.pause)
        order.needs_confirmation = needs_confirmation(
            order.status, facts, self.today, self.pause, self.split_since(order.terms)
        )
        # Una sola vez: cada orden que se muestra suma lo que apartan todas las demás
        order.reserved = self._reserve(order)

    def forget_fill(self, order: Order, transaction_id: uuid.UUID) -> None:
        """Deja la orden como quedaría sin ese movimiento."""
        order.fills = [f for f in order.fills if f.transaction_id != transaction_id]
        self._evaluate(order)

    def split_since(self, terms: OrderTerms) -> bool:
        moment = self.splits.get(terms.listing_id)
        return moment is not None and terms.recorded_at is not None and moment > terms.recorded_at

    def in_progress(self, mode: str, excluding: uuid.UUID | None = None) -> list[Order]:
        return [o for o in self.orders.values()
                if o.row.mode == mode and o.status in IN_PROGRESS and o.row.id != excluding]

    @staticmethod
    def _reserve(order: Order) -> Reserve:
        t = order.terms
        if order.status not in IN_PROGRESS:
            return Reserve()
        return reserve(t.side, order.pending, t.limit_price, t.commission_rate, t.vat_rate)

    # ---- Lo disponible

    def _current_practice(self, order_id: uuid.UUID) -> list[PracticeFill]:
        """Las ejecuciones posteriores al último reinicio."""
        since = self.practice_since
        return [f for f in self._practice_fills[order_id] if since is None or f.recorded_at > since]

    def account(self, mode: str, account_id: uuid.UUID) -> AccountState:
        key = mode, account_id
        if key not in self._accounts:
            # La práctica parte de los mismos movimientos reales
            if account_id not in self._entries:
                self._entries[account_id] = load_entries(self.db, account_id)
            entries, consistent = self._entries[account_id], True
            if mode == "practice":
                fills = sorted(
                    ((f, o.terms) for o in self.orders.values()
                     if o.row.mode == "practice" and o.terms.account_id == account_id
                     for f in self._current_practice(o.row.id)),
                    key=lambda pair: pair[0].recorded_at,
                )
                entries, consistent = with_practice(account_id, entries, fills)
            self._accounts[key] = AccountState(
                replay(entries, self.today), cash_balances(entries, self.today), consistent
            )
        return self._accounts[key]

    def holding(self, mode: str, account_id: uuid.UUID, listing_id: uuid.UUID) -> Holding:
        return self.account(mode, account_id).holdings.get((account_id, listing_id), Holding())

    def free_cash(
        self, mode: str, account_id: uuid.UUID, currency: str, excluding: uuid.UUID | None = None
    ) -> Decimal:
        """Efectivo disponible menos lo apartado por las demás órdenes."""
        balance = self.account(mode, account_id).cash.get((account_id, currency), CashBalance())
        others = (o for o in self.in_progress(mode, excluding)
                  if o.terms.account_id == account_id and o.terms.currency == currency)
        return balance.available - sum((o.reserved.cash for o in others), ZERO)

    def free_quantity(
        self, mode: str, account_id: uuid.UUID, listing_id: uuid.UUID, excluding: uuid.UUID | None = None
    ) -> Decimal:
        others = (o for o in self.in_progress(mode, excluding)
                  if o.terms.account_id == account_id and o.terms.listing_id == listing_id)
        return self.holding(mode, account_id, listing_id).quantity - sum(
            (o.reserved.quantity for o in others), ZERO
        )

    # ---- Límites y referencias

    def used_this_month(self, mode: str, excluding: uuid.UUID | None = None) -> Decimal:
        """Lo ejecutado este mes y lo pendiente de las órdenes en curso. `excluding` omite solo lo pendiente."""
        month = (self.today.year, self.today.month)
        since = self.practice_since if mode == "practice" else None
        executed = sum(
            (in_mxn(f.gross, f.fx_to_base) for o in self.orders.values() if o.row.mode == mode for f in o.fills
             if (f.trade_date.year, f.trade_date.month) == month and (since is None or f.recorded_at > since)),
            ZERO,
        )
        pending = sum((self.pending_mxn(o.terms, o.pending) for o in self.in_progress(mode, excluding)), ZERO)
        return executed + pending

    @staticmethod
    def pending_mxn(terms: OrderTerms, pending: Decimal) -> Decimal:
        return in_mxn(in_mxn(pending * terms.limit_price, None), terms.fx_to_base)

    def practiced(self, side: str) -> bool:
        return any(o.row.mode == "practice" and o.status == "filled" and o.terms.side == side
                   for o in self.orders.values())

    @cached_property
    def prices(self) -> dict:
        return latest_prices(self.db, self.today)

    @cached_property
    def rate(self):
        return latest_rate(self.db, self.today)
