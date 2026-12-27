"""Lecturas del libro: movimientos en memoria, lista filtrada y su forma pública."""

import base64
import binascii
import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Select, and_, select, tuple_
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Listing
from app.core.errors import invalid
from app.evidence.models import TransactionEvidence
from app.fixed_income.terms import current
from app.ledger.entries import Entry, Leg
from app.ledger.models import Transaction, TransactionLeg
from app.ledger.schemas import LegOut, TransactionOut


@dataclass(frozen=True)
class Filters:
    account_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    instrument_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None
    market: str | None = None
    type: str | None = None
    contract_id: uuid.UUID | None = None


def to_entry(row: Transaction) -> Entry:
    legs = tuple(
        Leg(leg.kind, leg.category, leg.listing_id, leg.quantity, leg.currency, leg.amount, leg.cost_amount)
        for leg in row.legs
    )
    return Entry(
        account_id=row.account_id, type=row.type, trade_date=row.trade_date, settlement_date=row.settlement_date,
        legs=legs, fx_to_base=row.fx_to_base, fx_date=row.fx_date, fx_source=row.fx_source,
        split_from=row.split_from, split_to=row.split_to, reverses_id=row.reverses_id, note=row.note,
        contract_id=row.contract_id, scheduled_date=row.scheduled_date, order_id=row.order_id,
        id=row.id, sequence=row.sequence,
    )


def load_entries(
    db: Session, account_id: uuid.UUID | None = None, types: Collection[str] | None = None
) -> list[Entry]:
    """El libro completo en memoria. Lee columnas y no objetos del ORM: con miles de movimientos es la mayor parte
    del tiempo de respuesta. Con `types` hay que incluir REVERSAL para poder excluir lo cancelado."""
    where = []
    if account_id:
        where.append(Transaction.account_id == account_id)
    if types:
        where.append(Transaction.type.in_(types))
    t, x = Transaction, TransactionLeg
    legs: dict[uuid.UUID, list[Leg]] = defaultdict(list)
    query = select(
        x.transaction_id, x.kind, x.category, x.listing_id, x.quantity, x.currency, x.amount, x.cost_amount
    ).order_by(x.transaction_id, x.position)
    if where:
        query = query.join(t, t.id == x.transaction_id).where(*where)
    for transaction_id, *leg in db.execute(query):
        legs[transaction_id].append(Leg(*leg))
    query = select(
        t.id, t.account_id, t.type, t.trade_date, t.settlement_date, t.fx_to_base, t.fx_date, t.fx_source,
        t.split_from, t.split_to, t.reverses_id, t.note, t.contract_id, t.scheduled_date, t.order_id, t.sequence,
    ).where(*where)
    return [Entry(legs=tuple(legs[row.id]), **row._mapping) for row in db.execute(query)]


def _filtered(filters: Filters) -> Select:
    query = (
        select(Transaction)
        .options(selectinload(Transaction.legs).joinedload(TransactionLeg.listing))
        .order_by(Transaction.trade_date.desc(), Transaction.sequence.desc())
    )
    if filters.account_id:
        query = query.where(Transaction.account_id == filters.account_id)
    if filters.date_from:
        query = query.where(Transaction.trade_date >= filters.date_from)
    if filters.date_to:
        query = query.where(Transaction.trade_date <= filters.date_to)
    if filters.contract_id:
        query = query.where(Transaction.contract_id == filters.contract_id)
    if filters.type:
        query = query.where(Transaction.type == filters.type)
    listing = []
    if filters.instrument_id:
        listing.append(Listing.instrument_id == filters.instrument_id)
    if filters.listing_id:
        listing.append(Listing.id == filters.listing_id)
    if filters.market:
        listing.append(Listing.market == filters.market)
    if listing:
        query = query.where(Transaction.legs.any(TransactionLeg.listing.has(and_(*listing))))
    return query


def _encode(row: Transaction) -> str:
    return base64.urlsafe_b64encode(f"{row.trade_date.isoformat()}|{row.sequence}".encode()).decode()


def _decode(cursor: str) -> tuple[date, int]:
    try:
        day, sequence = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return date.fromisoformat(day), int(sequence)
    except (ValueError, binascii.Error) as error:
        raise invalid({"cursor": "Valor no válido"}) from error


def page(db: Session, filters: Filters, cursor: str | None, limit: int) -> tuple[list[Transaction], str | None]:
    query = _filtered(filters)
    if cursor:
        query = query.where(tuple_(Transaction.trade_date, Transaction.sequence) < _decode(cursor))
    rows = list(db.scalars(query.limit(limit + 1)))
    return rows[:limit], _encode(rows[limit - 1]) if len(rows) > limit else None


def every(db: Session, filters: Filters) -> list[Transaction]:
    return list(db.scalars(_filtered(filters)))


def present(db: Session, rows: Iterable[Transaction]) -> list[TransactionOut]:
    rows = list(rows)
    ids = [r.id for r in rows]
    found = db.execute(select(Transaction.reverses_id, Transaction.id).where(Transaction.reverses_id.in_(ids)))
    reversed_by = {original: reversal for original, reversal in found}
    evidence = defaultdict(list)
    links = select(TransactionEvidence.transaction_id, TransactionEvidence.evidence_id)
    for transaction_id, evidence_id in db.execute(links.where(TransactionEvidence.transaction_id.in_(ids))):
        evidence[transaction_id].append(evidence_id)
    contracts = current(db, {r.contract_id for r in rows if r.contract_id})
    return [
        TransactionOut(
            id=r.id, account_id=r.account_id, type=r.type, trade_date=r.trade_date, settlement_date=r.settlement_date,
            fx_to_base=r.fx_to_base, fx_date=r.fx_date, fx_source=r.fx_source,
            split_from=r.split_from, split_to=r.split_to, contract_id=r.contract_id,
            contract_alias=contracts[r.contract_id].alias if r.contract_id else None, scheduled_date=r.scheduled_date,
            order_id=r.order_id,
            legs=[
                LegOut(
                    kind=leg.kind, category=leg.category, listing_id=leg.listing_id,
                    market=leg.listing.market if leg.listing else None,
                    ticker=leg.listing.ticker if leg.listing else None,
                    quantity=leg.quantity, currency=leg.currency, amount=leg.amount, cost_amount=leg.cost_amount,
                )
                for leg in r.legs
            ],
            reverses_id=r.reverses_id, reversed_by_id=reversed_by.get(r.id), replaces_id=r.replaces_id,
            evidence_ids=evidence[r.id], source=r.source, note=r.note, recorded_at=r.recorded_at,
        )
        for r in rows
    ]
