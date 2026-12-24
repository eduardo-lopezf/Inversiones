"""Registra lo que el usuario vio en la institución y lo compara con el libro."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.audit import service as audit
from app.catalog.models import MARKET_NAMES, Listing
from app.core.errors import invalid, not_found
from app.evidence.service import all_visible
from app.fixed_income import terms as contract_terms
from app.fixed_income.terms import Known
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger.accounts import lock
from app.ledger.models import Account
from app.ledger.queries import load_entries
from app.reconciliation.compare import (
    CASH_AVAILABLE,
    CASH_TOTAL,
    CONTRACT,
    CONTRACT_UNKNOWN,
    SECURITY,
    Item,
    Key,
    Subject,
    calculated_balances,
    compare,
    status_of,
)
from app.reconciliation.models import Reconciliation, ReconciliationItem
from app.reconciliation.schemas import ItemOut, ReconciliationInput, ReconciliationOut

LOADED = selectinload(Reconciliation.items).options(joinedload(ReconciliationItem.listing))
CASH_LABELS = {CASH_TOTAL: "Efectivo total", CASH_AVAILABLE: "Efectivo disponible"}


Contracts = dict[uuid.UUID, Known]


def _subject(item: ReconciliationItem) -> Subject:
    if item.reference:
        return item.currency, item.reference
    return item.listing_id or item.contract_id or item.currency


def _label(item: ReconciliationItem, contracts: Contracts) -> str:
    if item.contract_id:
        return contracts[item.contract_id].alias
    if item.reference:
        return f"Sin registrar: {item.reference}"
    if item.listing:
        return f"{item.listing.ticker} ({MARKET_NAMES[item.listing.market]})"
    return f"{CASH_LABELS[item.kind]} {item.currency}"


def _present(row: Reconciliation, contracts: Contracts) -> ReconciliationOut:
    return ReconciliationOut(
        id=row.id, account_id=row.account_id, as_of=row.as_of, status=row.status, observed_at=row.observed_at,
        evidence_id=row.evidence_id,
        items=[
            ItemOut(
                kind=i.kind, listing_id=i.listing_id, contract_id=i.contract_id, currency=i.currency,
                label=_label(i, contracts), observed=i.observed, calculated=i.calculated,
                difference=i.difference,
            )
            for i in row.items
        ],
    )


def _load(db: Session, reconciliation_id: uuid.UUID) -> Reconciliation:
    query = select(Reconciliation).options(LOADED).where(Reconciliation.id == reconciliation_id)
    return db.scalars(query.execution_options(populate_existing=True)).one()


def _observed(db: Session, data: ReconciliationInput, contracts: Contracts) -> dict[Key, Decimal]:
    errors: dict[str, str] = {}
    if db.get(Account, data.account_id) is None:
        errors["account_id"] = "No existe esta cuenta"
    if data.as_of > today(db):
        errors["as_of"] = "No puede ser una fecha futura"
    if data.evidence_id and not all_visible(db, [data.evidence_id]):
        errors["evidence_id"] = "No existe esta evidencia"
    captured = data.securities or data.cash or data.contracts or data.unknown_contracts
    if not captured and not errors:
        errors["securities"] = "Captura al menos un saldo"

    listing_ids = [s.listing_id for s in data.securities]
    known = set(db.scalars(select(Listing.id).where(Listing.id.in_(listing_ids))))
    if len(set(listing_ids)) < len(listing_ids):
        errors["securities"] = "Hay un ETF repetido"
    errors |= {f"securities.{n}.listing_id": "No existe este ETF" for n, x in enumerate(listing_ids) if x not in known}
    if len({c.currency for c in data.cash}) < len(data.cash):
        errors["cash"] = "Hay una moneda repetida"

    contract_ids = [c.contract_id for c in data.contracts]
    if len(set(contract_ids)) < len(contract_ids):
        errors["contracts"] = "Hay un contrato repetido"
    errors |= {
        f"contracts.{n}.contract_id": "No existe este contrato en la cuenta"
        for n, x in enumerate(contract_ids) if x not in contracts
    }
    if len({c.reference.lower() for c in data.unknown_contracts}) < len(data.unknown_contracts):
        errors["unknown_contracts"] = "Hay una referencia repetida"
    if errors:
        raise invalid(errors)

    observed: dict[Key, Decimal] = {(SECURITY, s.listing_id): s.quantity for s in data.securities}
    observed |= {(CONTRACT, c.contract_id): c.principal for c in data.contracts}
    observed |= {(CONTRACT_UNKNOWN, (c.currency, c.reference)): c.principal for c in data.unknown_contracts}
    for cash in data.cash:
        observed[CASH_TOTAL, cash.currency] = cash.total
        if cash.available is not None:
            observed[CASH_AVAILABLE, cash.currency] = cash.available
    return observed


def _row(ctx: Context, item: Item, position: int, contracts: Contracts) -> ReconciliationItem:
    if item.kind == SECURITY:
        subject = {"listing_id": item.key}
    elif item.kind == CONTRACT:
        subject = {"contract_id": item.key, "currency": contracts[item.key].currency}
    elif item.kind == CONTRACT_UNKNOWN:
        subject = dict(zip(("currency", "reference"), item.key, strict=True))
    else:
        subject = {"currency": item.key}
    return ReconciliationItem(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, position=position, kind=item.kind,
        observed=item.observed, calculated=item.calculated, difference=item.difference, **subject,
    )


def create(ctx: Context, data: ReconciliationInput) -> ReconciliationOut:
    with ctx.tx() as db:
        # Con la cuenta bloqueada, ningún movimiento se registra entre el cálculo y el resultado
        lock(db, data.account_id)
        contracts = contract_terms.current(db, account_id=data.account_id)
        observed = _observed(db, data, contracts)
        items = compare(observed, calculated_balances(load_entries(db, data.account_id), data.as_of))
        row = Reconciliation(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, account_id=data.account_id, as_of=data.as_of,
            status=status_of(items), evidence_id=data.evidence_id,
            items=[_row(ctx, item, n, contracts) for n, item in enumerate(items)],
        )
        db.add(row)
        db.flush()
        audit.record(db, ctx, "reconciliation.create", row.id)
        return _present(_load(db, row.id), contracts)


def recalculate(ctx: Context, reconciliation_id: uuid.UUID) -> ReconciliationOut:
    """Conserva lo observado y actualiza lo calculado contra el libro actual."""
    with ctx.tx() as db:
        account_id = db.scalar(select(Reconciliation.account_id).where(Reconciliation.id == reconciliation_id))
        if account_id is None:
            raise not_found("la conciliación")
        lock(db, account_id)
        contracts = contract_terms.current(db, account_id=account_id)
        row = _load(db, reconciliation_id)
        captured = {(i.kind, _subject(i)): i for i in row.items if i.observed is not None}
        # Lo no capturado se vuelve a deducir desde cero
        row.items = list(captured.values())
        db.flush()

        observed = {key: item.observed for key, item in captured.items()}
        items = compare(observed, calculated_balances(load_entries(db, account_id), row.as_of))
        for position, item in enumerate(items):
            if existing := captured.get((item.kind, item.key)):
                existing.calculated, existing.difference = item.calculated, item.difference
            else:
                row.items.append(_row(ctx, item, position, contracts))
        row.status = status_of(items)
        audit.record(db, ctx, "reconciliation.recalculate", row.id)
        db.flush()
        return _present(_load(db, row.id), contracts)


def every(db: Session) -> list[ReconciliationOut]:
    query = (
        select(Reconciliation)
        .options(LOADED)
        .order_by(Reconciliation.as_of.desc(), Reconciliation.observed_at.desc())
        .limit(200)
    )
    rows = db.scalars(query).all()
    used = {i.contract_id for row in rows for i in row.items if i.contract_id}
    contracts = contract_terms.current(db, used) if used else {}
    return [_present(row, contracts) for row in rows]
