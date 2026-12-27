"""Límites, comisiones, tasas, paro y habilitación. Ampliar pide el código; reducir o detener, no."""

import uuid
from collections.abc import Callable
from datetime import date

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.catalog.models import Listing
from app.core.errors import Problem, invalid
from app.identity.context import Context
from app.identity.second_factor import guarded_tx, use_code
from app.ledger.models import Account
from app.trading import rules
from app.trading.book import Book
from app.trading.locks import lock_orders
from app.trading.models import (
    OrderEvent,
    OrderProposal,
    SaleTaxRate,
    TradingControl,
    TradingFees,
    TradingLimits,
    TradingLimitsListing,
)
from app.trading.rejections import audited
from app.trading.schemas import (
    ContributionDue,
    ControlInput,
    Fees,
    Limits,
    LimitsInput,
    LimitUsage,
    Practice,
    SaleTaxRateInput,
    SaleTaxRateOut,
    TradingSettings,
)
from app.trading.schemas import Rules as RulesInput

ACTIONS = {
    "PAUSE": "trading.pause", "RESUME": "trading.resume", "ENABLE_REAL": "trading.enable_real",
    "PRACTICE_RESET": "trading.practice_reset",
}


def tax_rates(db: Session, country: str) -> list[SaleTaxRate]:
    """La última versión de cada listado y fecha, de la vigencia más reciente a la más antigua."""
    query = (
        select(SaleTaxRate).where(SaleTaxRate.country == country)
        .order_by(SaleTaxRate.valid_from.desc(), SaleTaxRate.recorded_at.desc())
    )
    latest: dict[tuple, SaleTaxRate] = {}
    for row in db.scalars(query):
        latest.setdefault((row.listing_id, row.valid_from), row)
    return list(latest.values())


def _limits_out(row: TradingLimits | None) -> Limits | None:
    return row and Limits(
        max_order_mxn=row.max_order_mxn, max_month_mxn=row.max_month_mxn, max_price_age_days=row.max_price_age_days,
        listing_ids=sorted(row.listing_ids),
    )


def _contributions_due(db: Session, book: Book) -> list[ContributionDue]:
    """Las que ya tocaban y no tienen una propuesta real. Una de práctica no cuenta."""
    query = (
        select(OrderProposal.account_id, func.max(OrderProposal.recorded_at))
        .where(OrderProposal.kind == "CONTRIBUTION", OrderProposal.mode == "real").group_by(OrderProposal.account_id)
    )
    proposed = {account_id: moment.astimezone(book.zone).date() for account_id, moment in db.execute(query)}
    due = []
    for r in rules.latest(db):
        day = rules.last_scheduled(r.contribution_days, book.today)
        if day is None or day <= r.recorded_at.astimezone(book.zone).date():
            continue
        if proposed.get(r.account_id, date.min) < day:
            due.append(ContributionDue(
                account_id=r.account_id, due_date=day, amount=r.contribution_amount, currency=r.currency
            ))
    return due


def present(db: Session) -> TradingSettings:
    book = Book(db)
    usage = []
    for mode in ("real", "practice"):
        used = book.used_this_month(mode)
        left = max(book.limits.max_month_mxn - used, 0 * used) if book.limits else None
        usage.append(LimitUsage(mode=mode, used_month_mxn=used, left_month_mxn=left))
    return TradingSettings(
        paused=book.pause.active, real_enabled=book.real_enabled,
        practice=Practice(buy_done=book.practiced("BUY"), sell_done=book.practiced("SELL")),
        limits=_limits_out(book.limits), usage=usage,
        fees=[
            Fees(account_id=f.account_id, commission_rate=f.commission_rate, vat_rate=f.vat_rate)
            for f in book.fees.values()
        ],
        rules=rules.current(db),
        sale_tax_rates=[
            SaleTaxRateOut(
                listing_id=r.listing_id, country=r.country, rate=r.rate, valid_from=r.valid_from, source=r.source
            )
            for r in tax_rates(db, book.workspace.tax_country)
        ],
        contributions_due=_contributions_due(db, book),
    )


def settings(ctx: Context) -> TradingSettings:
    with ctx.tx() as db:
        return present(db)


def _change(ctx: Context, action: str, apply: Callable[[Session], uuid.UUID | None]) -> TradingSettings:
    """Bloquea las órdenes, aplica, audita y devuelve la configuración. `apply` da el registro creado, si hubo."""
    with audited(ctx, action), guarded_tx(ctx) as db:
        lock_orders(db, ctx.workspace_id)
        if created := apply(db):
            db.flush()
            audit.record(db, ctx, action, created)
            db.expire_all()
        return present(db)


def record_local_pause(db: Session, workspace_id: uuid.UUID) -> None:
    db.execute(insert(TradingControl).values(id=uuid.uuid4(), workspace_id=workspace_id, kind="PAUSE"))


def _can_enable(book: Book) -> None:
    missing = [
        message for ready, message in (
            (book.limits, "define tus límites"),
            (book.fees, "registra la comisión de una cuenta"),
            (book.practiced("BUY"), "completa una compra de práctica"),
            (book.practiced("SELL"), "completa una venta de práctica"),
        ) if not ready
    ]
    if missing:
        raise Problem(409, "not_ready", "Todavía no puedes habilitar órdenes reales", f"Falta: {', '.join(missing)}.")


def control(ctx: Context, data: ControlInput) -> TradingSettings:
    def apply(db: Session) -> uuid.UUID | None:
        book = Book(db)
        match data.kind:
            case "PAUSE" if book.pause.active:
                return None
            case "RESUME" if not book.pause.active:
                return None
            case "ENABLE_REAL" if book.real_enabled:
                return None
            case "RESUME":
                use_code(db, ctx, data.code)
            case "ENABLE_REAL":
                _can_enable(book)
                use_code(db, ctx, data.code)
            case "PRACTICE_RESET":
                db.add_all(
                    OrderEvent(id=uuid.uuid4(), workspace_id=ctx.workspace_id, order_id=o.row.id, kind="CLOSED",
                               outcome="cancelled", recorded_by=ctx.user_id)
                    for o in book.in_progress("practice")
                )
        row = TradingControl(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, kind=data.kind, recorded_by=ctx.user_id
        )
        db.add(row)
        return row.id

    return _change(ctx, ACTIONS[data.kind], apply)


def _widens(new: Limits, old: TradingLimits | None) -> bool:
    return (
        old is None or new.max_order_mxn > old.max_order_mxn or new.max_month_mxn > old.max_month_mxn
        or new.max_price_age_days > old.max_price_age_days or not set(new.listing_ids) <= old.listing_ids
    )


def _check_listings(db: Session, ids: list[uuid.UUID], field: str) -> None:
    if len(set(db.scalars(select(Listing.id).where(Listing.id.in_(ids))))) < len(set(ids)):
        raise invalid({field: "No existe este ETF"})


def set_limits(ctx: Context, data: LimitsInput) -> TradingSettings:
    if data.max_month_mxn < data.max_order_mxn:
        raise invalid({"max_month_mxn": "No puede ser menor que el máximo por orden"})

    def apply(db: Session) -> uuid.UUID:
        _check_listings(db, data.listing_ids, "listing_ids")
        current = db.scalars(select(TradingLimits).order_by(TradingLimits.recorded_at.desc()).limit(1)).first()
        if _widens(data, current):
            use_code(db, ctx, data.code)
        row = TradingLimits(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, max_order_mxn=data.max_order_mxn,
            max_month_mxn=data.max_month_mxn, max_price_age_days=data.max_price_age_days, recorded_by=ctx.user_id,
            listings=[TradingLimitsListing(listing_id=i, workspace_id=ctx.workspace_id) for i in data.listing_ids],
        )
        db.add(row)
        return row.id

    return _change(ctx, "trading.limits", apply)


def set_fees(ctx: Context, data: Fees) -> TradingSettings:
    def apply(db: Session) -> uuid.UUID:
        if db.get(Account, data.account_id) is None:
            raise invalid({"account_id": "No existe esta cuenta"})
        row = TradingFees(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, recorded_by=ctx.user_id, **data.model_dump()
        )
        db.add(row)
        return row.id

    return _change(ctx, "trading.fees", apply)


def set_sale_tax_rate(ctx: Context, data: SaleTaxRateInput) -> TradingSettings:
    def apply(db: Session) -> uuid.UUID:
        _check_listings(db, [data.listing_id], "listing_id")
        row = SaleTaxRate(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, country=Book(db).workspace.tax_country,
            recorded_by=ctx.user_id, **data.model_dump(),
        )
        db.add(row)
        return row.id

    return _change(ctx, "trading.sale_tax_rate", apply)


def set_rules(ctx: Context, data: RulesInput) -> TradingSettings:
    return _change(ctx, "trading.rules", lambda db: rules.add(ctx, db, data))
