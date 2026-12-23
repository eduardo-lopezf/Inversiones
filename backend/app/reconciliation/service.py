"""Registra lo que el usuario vio en la institución y lo compara con el libro."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.audit import service as audit
from app.catalog.models import MARKET_NAMES, Listing
from app.core.errors import invalid, not_found
from app.evidence.service import all_visible
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger.accounts import lock
from app.ledger.models import Account
from app.ledger.queries import load_entries
from app.reconciliation.compare import (
    CASH_AVAILABLE,
    CASH_TOTAL,
    SECURITY,
    Item,
    Key,
    calculated_balances,
    compare,
    status_of,
)
from app.reconciliation.models import Reconciliation, ReconciliationItem
from app.reconciliation.schemas import ItemOut, ReconciliationInput, ReconciliationOut

LOADED = selectinload(Reconciliation.items).options(joinedload(ReconciliationItem.listing))
CASH_LABELS = {CASH_TOTAL: "Efectivo total", CASH_AVAILABLE: "Efectivo disponible"}


def _label(item: ReconciliationItem) -> str:
    if item.listing:
        return f"{item.listing.ticker} ({MARKET_NAMES[item.listing.market]})"
    return f"{CASH_LABELS[item.kind]} {item.currency}"


def _present(row: Reconciliation) -> ReconciliationOut:
    return ReconciliationOut(
        id=row.id, account_id=row.account_id, as_of=row.as_of, status=row.status, observed_at=row.observed_at,
        evidence_id=row.evidence_id,
        items=[
            ItemOut(
                kind=i.kind, listing_id=i.listing_id, currency=i.currency, label=_label(i),
                observed=i.observed, calculated=i.calculated, difference=i.difference,
            )
            for i in row.items
        ],
    )


def _load(db: Session, reconciliation_id: uuid.UUID) -> Reconciliation:
    query = select(Reconciliation).options(LOADED).where(Reconciliation.id == reconciliation_id)
    return db.scalars(query.execution_options(populate_existing=True)).one()


def _observed(db: Session, data: ReconciliationInput) -> dict[Key, Decimal]:
    errors: dict[str, str] = {}
    if db.get(Account, data.account_id) is None:
        errors["account_id"] = "No existe esta cuenta"
    if data.as_of > today(db):
        errors["as_of"] = "No puede ser una fecha futura"
    if data.evidence_id and not all_visible(db, [data.evidence_id]):
        errors["evidence_id"] = "No existe esta evidencia"
    if not data.securities and not data.cash and not errors:
        errors["securities"] = "Captura al menos un saldo"

    listing_ids = [s.listing_id for s in data.securities]
    known = set(db.scalars(select(Listing.id).where(Listing.id.in_(listing_ids))))
    if len(set(listing_ids)) < len(listing_ids):
        errors["securities"] = "Hay un ETF repetido"
    errors |= {f"securities.{n}.listing_id": "No existe este ETF" for n, x in enumerate(listing_ids) if x not in known}
    if len({c.currency for c in data.cash}) < len(data.cash):
        errors["cash"] = "Hay una moneda repetida"
    if errors:
        raise invalid(errors)

    observed: dict[Key, Decimal] = {(SECURITY, s.listing_id): s.quantity for s in data.securities}
    for cash in data.cash:
        observed[CASH_TOTAL, cash.currency] = cash.total
        if cash.available is not None:
            observed[CASH_AVAILABLE, cash.currency] = cash.available
    return observed


def _row(ctx: Context, item: Item, position: int) -> ReconciliationItem:
    security = item.kind == SECURITY
    return ReconciliationItem(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, position=position, kind=item.kind,
        listing_id=item.key if security else None, currency=None if security else item.key,
        observed=item.observed, calculated=item.calculated, difference=item.difference,
    )


def create(ctx: Context, data: ReconciliationInput) -> ReconciliationOut:
    with ctx.tx() as db:
        observed = _observed(db, data)
        # Con la cuenta bloqueada, ningún movimiento se registra entre el cálculo y el resultado
        lock(db, data.account_id)
        items = compare(observed, calculated_balances(load_entries(db, data.account_id), data.as_of))
        row = Reconciliation(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, account_id=data.account_id, as_of=data.as_of,
            status=status_of(items), evidence_id=data.evidence_id,
            items=[_row(ctx, item, n) for n, item in enumerate(items)],
        )
        db.add(row)
        db.flush()
        audit.record(db, ctx, "reconciliation.create", row.id)
        return _present(_load(db, row.id))


def recalculate(ctx: Context, reconciliation_id: uuid.UUID) -> ReconciliationOut:
    """Conserva lo observado y actualiza lo calculado contra el libro actual."""
    with ctx.tx() as db:
        account_id = db.scalar(select(Reconciliation.account_id).where(Reconciliation.id == reconciliation_id))
        if account_id is None:
            raise not_found("la conciliación")
        lock(db, account_id)
        row = _load(db, reconciliation_id)
        captured = {(i.kind, i.listing_id or i.currency): i for i in row.items if i.observed is not None}
        # Lo no capturado se vuelve a deducir desde cero
        row.items = list(captured.values())
        db.flush()

        observed = {key: item.observed for key, item in captured.items()}
        items = compare(observed, calculated_balances(load_entries(db, account_id), row.as_of))
        for position, item in enumerate(items):
            if existing := captured.get((item.kind, item.key)):
                existing.calculated, existing.difference = item.calculated, item.difference
            else:
                row.items.append(_row(ctx, item, position))
        row.status = status_of(items)
        audit.record(db, ctx, "reconciliation.recalculate", row.id)
        db.flush()
        return _present(_load(db, row.id))


def every(db: Session) -> list[ReconciliationOut]:
    query = (
        select(Reconciliation)
        .options(LOADED)
        .order_by(Reconciliation.as_of.desc(), Reconciliation.observed_at.desc())
        .limit(200)
    )
    return [_present(row) for row in db.scalars(query)]
