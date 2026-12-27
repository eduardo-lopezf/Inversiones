"""Propuestas de aportación y rebalanceo con las reglas de una cuenta. Prepararlas no autoriza nada."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import MARKET_NAMES, Listing
from app.core.decimals import CONTEXT, round_display, to_cents, to_text
from app.core.errors import Problem, invalid
from app.identity.context import Context
from app.ledger.accounts import lock as lock_account
from app.ledger.models import Account
from app.trading import rules
from app.trading.allocation import Asset, Bounds, Plan, Trade, contribute, rebalance
from app.trading.book import Book
from app.trading.checks import PRACTICE_PRICE_AGE, check
from app.trading.costs import ZERO
from app.trading.locks import lock_orders
from app.trading.models import InvestmentRules, OrderProposal, OrderTerms, TradingRequest
from app.trading.orders import View, add_order, build_terms, cost_out, digest_of, find_request
from app.trading.rejections import audited
from app.trading.schemas import (
    Allocation,
    OrderOut,
    PreparedProposal,
    Proposal,
    ProposalInput,
    ProposalPrice,
    ProposalRate,
    ProposedOrder,
    TermsInput,
)

# Lo que admite un precio límite
TICK = Decimal("0.0001")


@dataclass(frozen=True)
class Calculated:
    rules: InvestmentRules
    proposal: Proposal
    terms: list[OrderTerms]


@dataclass
class _Calculation:
    ctx: Context
    db: Session
    book: Book
    rules: InvestmentRules
    mode: str

    def __post_init__(self) -> None:
        book, r = self.book, self.rules
        held = {
            listing_id: h.quantity
            for (_, listing_id), h in book.account(self.mode, r.account_id).holdings.items() if h.quantity > 0
        }
        included = {t.instrument_id for t in r.targets}
        rows = self.db.scalars(select(Listing).where(Listing.id.in_({*held, *(t.listing_id for t in r.targets)})))
        listings = {row.id: row for row in rows}
        self.listings = {i: x for i, x in listings.items() if x.instrument_id in included}
        self.held = {i: q for i, q in held.items() if i in self.listings}
        self.outside = sorted({listings[i].ticker for i in held if i not in self.listings})
        currencies = {r.currency, *(x.currency for x in self.listings.values())}
        self.needs_rate = currencies != {"MXN"}
        self._require_recent()

    def _require_recent(self) -> None:
        """Con un dato faltante o antiguo no se calcula nada (FR-017)."""
        book = self.book
        age = book.limits.max_price_age_days if book.limits else PRACTICE_PRICE_AGE

        def problem(quote) -> str | None:
            if quote is None:
                return "falta"
            return f"es del {quote.date:%d/%m/%Y}" if (book.today - quote.date).days > age else None

        ordered = sorted(self.listings.values(), key=lambda x: (x.ticker, x.market))
        prices = [f"{x.ticker} ({MARKET_NAMES[x.market]}): {found}" for x in ordered
                  if (found := problem(book.prices.get(x.id)))]
        rate = problem(book.rate) if self.needs_rate else None
        if prices:
            detail = "; ".join(prices + ([f"tipo de cambio: {rate}"] if rate else []))
            raise Problem(422, "stale_price", "Actualiza los precios para calcular la propuesta", f"{detail}.")
        if rate:
            raise Problem(422, "stale_fx", "Actualiza el tipo de cambio para calcular la propuesta",
                          f"El tipo de cambio {rate}.")

    def _converted(self, amount: Decimal, currency: str) -> Decimal:
        if currency == self.rules.currency:
            return amount
        rate = self.book.rate.value
        return amount * rate if currency == "USD" else CONTEXT.divide(amount, rate)

    def assets(self) -> list[Asset]:
        book, r = self.book, self.rules
        found = []
        for target in r.targets:
            value = sum(
                (self._converted(q * book.prices[i].value, self.listings[i].currency)
                 for i, q in self.held.items() if self.listings[i].instrument_id == target.instrument_id), ZERO,
            )
            found.append(Asset(
                instrument_id=target.instrument_id, name=self.listings[target.listing_id].ticker, target=target.weight,
                value=value, price=max(round_display(book.prices[target.listing_id].value, 4), TICK),
                free=book.free_quantity(self.mode, r.account_id, target.listing_id),
                allowed=book.limits is None or target.listing_id in book.limits.listing_ids,
            ))
        return found

    def bounds(self) -> Bounds:
        book = self.book
        fees, limits = book.fees[self.rules.account_id], book.limits
        return Bounds(
            fees.commission_rate, fees.vat_rate, book.rate.value if self.rules.currency == "USD" else None,
            limits and limits.max_order_mxn,
            limits and max(limits.max_month_mxn - book.used_this_month(self.mode), ZERO),
        )

    def terms(self, trade: Trade) -> OrderTerms:
        listing_id = next(t.listing_id for t in self.rules.targets if t.instrument_id == trade.asset.instrument_id)
        data = TermsInput(
            account_id=self.rules.account_id, listing_id=listing_id, side=trade.side, quantity=trade.quantity,
            limit_price=trade.asset.price,
        )
        return build_terms(self.ctx, self.db, self.book, uuid.uuid4(), data)

    def notes(self) -> list[str]:
        found = []
        if self.outside:
            found.append(f"No se cuentan los ETF que no están en tus reglas: {', '.join(self.outside)}.")
        waiting = sum(1 for o in self.book.in_progress(self.mode) if o.terms.account_id == self.rules.account_id)
        if waiting:
            found.append(f"La distribución todavía no incluye tus órdenes en curso en esta cuenta: {waiting}.")
        return found


def _plan(calc: _Calculation, assets: list[Asset], kind: str, amount: Decimal | None) -> Plan:
    r, book = calc.rules, calc.book
    if kind == "CONTRIBUTION":
        free = max(book.free_cash(calc.mode, r.account_id, r.currency), ZERO)
        plan = contribute(assets, min(amount, free), calc.bounds())
        if free < amount:
            plan.notes.insert(0, f"Se redujo a los {to_text(free)} {r.currency} disponibles en la cuenta.")
        return plan
    plan = rebalance(assets, r.tolerance, calc.bounds())
    if not r.allow_sells:
        return Plan(plan.gaps, notes=["Tus reglas no permiten ventas, así que no hay rebalanceo."])
    if plan.next_buys:
        plan.notes.append(
            "Las compras son previstas: genera una aportación cuando liquiden las ventas. "
            "No se descuentan de tu máximo mensual."
        )
    return plan


def _calculate(ctx: Context, db: Session, book: Book, account_id: uuid.UUID, kind: str, mode: str,
               amount: Decimal | None) -> Calculated:
    if db.get(Account, account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    r = next((x for x in rules.latest(db) if x.account_id == account_id), None)
    if r is None:
        raise Problem(409, "rules_missing", "Esta cuenta no tiene reglas", "Defínelas en Reglas y límites.")
    if kind == "REBALANCE" and amount is not None:
        raise invalid({"amount": "Solo se usa en una aportación"})
    if kind == "CONTRIBUTION":
        amount = r.contribution_amount if amount is None else amount
        if amount is None:
            raise invalid({"amount": "Indica el importe de la aportación"})
    if mode == "real" and book.limits is None:
        raise Problem(409, "limits_missing", "Primero define tus límites", "Hazlo en Reglas y límites.")
    if account_id not in book.fees:
        raise Problem(409, "fees_missing", "Falta la comisión de esta cuenta", "Regístrala en Reglas y límites.")
    if not book.account(mode, account_id).consistent:
        raise Problem(409, "practice_reset_required", "Un movimiento real hizo imposible tu práctica. Reiníciala")

    calc, view = _Calculation(ctx, db, book, r, mode), View(book)
    assets = calc.assets()
    plan = _plan(calc, assets, kind, amount)

    def proposed(trade: Trade, terms: OrderTerms) -> ProposedOrder:
        return ProposedOrder(
            listing_id=terms.listing_id, ticker=terms.listing.ticker, market=terms.listing.market, side=trade.side,
            quantity=trade.quantity, limit_price=terms.limit_price, cost=cost_out(terms, trade.cost),
            sale_estimate=view.sale(mode, terms, trade.quantity),
        )

    # Lo que falta contar sale de las reglas y de la cuenta, no del cálculo
    terms = [calc.terms(t) for t in plan.trades]
    total = sum((a.value for a in assets), ZERO)
    listing_of = {t.instrument_id: calc.listings[t.listing_id] for t in r.targets}
    proposal = Proposal(
        kind=kind, mode=mode, account_id=account_id, currency=r.currency, as_of=book.today, amount=amount,
        prices=[
            ProposalPrice(listing_id=i, value=q.value, currency=x.currency, date=q.date, source=q.source)
            for i, x in sorted(calc.listings.items(), key=lambda pair: (pair[1].ticker, pair[1].market))
            for q in [book.prices[i]]
        ],
        fx=ProposalRate(rate=book.rate.value, date=book.rate.date, source=book.rate.source)
        if calc.needs_rate else None,
        allocation=[
            Allocation(
                instrument_id=a.instrument_id, name=listing_of[a.instrument_id].instrument.name,
                value=to_cents(a.value),
                weight=round_display(CONTEXT.divide(a.value * 100, total)) if total else None, target=a.target,
                gap=to_cents(plan.gaps[a.instrument_id]),
            )
            for a in assets
        ],
        orders=[proposed(*pair) for pair in zip(plan.trades, terms, strict=True)],
        next_buys=[proposed(t, calc.terms(t)) for t in plan.next_buys],
        leftover=plan.leftover, notes=plan.notes + calc.notes(),
    )
    return Calculated(r, proposal, terms)


def preview(ctx: Context, account_id: uuid.UUID, kind: str, mode: str, amount: Decimal | None) -> Proposal:
    with ctx.tx() as db:
        return _calculate(ctx, db, Book(db), account_id, kind, mode, amount).proposal


def _prepared(db: Session, proposal_id: uuid.UUID) -> PreparedProposal:
    db.flush()
    db.expire_all()
    book = Book(db)
    view = View(book)
    made = sorted((o for o in book.orders.values() if o.row.proposal_id == proposal_id),
                  key=lambda o: o.row.recorded_at)
    return PreparedProposal(
        proposal=Proposal.model_validate(db.get(OrderProposal, proposal_id).result),
        orders=[OrderOut(**view.order(o)) for o in made],
    )


def prepare(ctx: Context, data: ProposalInput) -> PreparedProposal:
    """Todas las órdenes o ninguna. Se calcula de nuevo: nadie envía cantidades ni precios."""
    with audited(ctx, "order_proposal.prepare"), ctx.tx() as db:
        lock_orders(db, ctx.workspace_id)
        digest = digest_of(data)
        if previous := find_request(db, ctx, data.request_id, digest):
            return _prepared(db, previous.proposal_id)
        if db.get(Account, data.account_id):
            lock_account(db, data.account_id)
        book = Book(db)
        found = _calculate(ctx, db, book, data.account_id, data.kind, data.mode, data.amount)
        if not found.terms:
            raise Problem(409, "nothing_to_prepare", "La propuesta no tiene órdenes", " ".join(found.proposal.notes))
        for ahead, terms in enumerate(found.terms):
            check(book, data.mode, terms, False, by_token=ctx.token_id is not None, ahead=ahead).raise_first()
        row = OrderProposal(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, kind=data.kind, mode=data.mode, rules_id=found.rules.id,
            account_id=data.account_id, amount=found.proposal.amount, result=found.proposal.model_dump(mode="json"),
        )
        db.add(row)
        db.flush()
        for terms in found.terms:
            add_order(ctx, db, data.mode, terms, data.rationale, row.id)
        db.add(TradingRequest(
            workspace_id=ctx.workspace_id, request_id=data.request_id, request_hash=digest, proposal_id=row.id,
        ))
        audit.record(db, ctx, "order_proposal.prepare", row.id)
        return _prepared(db, row.id)
