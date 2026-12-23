"""Única puerta de entrada al libro: borrador con vista previa y confirmación (research.md R5)."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.audit import service as audit
from app.catalog.models import Listing
from app.core.decimals import to_text
from app.core.errors import Problem, invalid, not_found
from app.evidence.models import TransactionEvidence
from app.evidence.service import all_visible
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger import corrections
from app.ledger.accounts import lock
from app.ledger.cost import Holding, InsufficientPosition, replay
from app.ledger.entries import Entry, effective
from app.ledger.legs import build_entry
from app.ledger.models import Account, Transaction, TransactionDraft, TransactionLeg
from app.ledger.positions import CashBalance, cash_balances
from app.ledger.queries import load_entries, present
from app.ledger.schemas import CorrectionInput, DraftOut, TransactionInput, TransactionOut
from app.reconciliation.status import mark_for_review

LIFETIME = timedelta(hours=24)
CHARGES = {"fee", "vat", "withholding"}
# Los movimientos por registrar van después de los existentes del mismo día
NEXT = 2**62


@dataclass
class Prepared:
    additions: list[Entry]
    effect: dict[str, Any]
    warnings: list[str]
    duplicates: list[uuid.UUID] = field(default_factory=list)
    evidence_ids: list[uuid.UUID] = field(default_factory=list)


def _signature(entry: Entry) -> tuple:
    """Cuenta, tipo, fecha, listado, cantidad e importe. Las comisiones no distinguen un duplicado."""
    cash = [leg for leg in entry.legs if leg.kind == "CASH"]
    main = [leg for leg in cash if leg.category not in CHARGES] or cash
    security = entry.security
    return (
        entry.type, entry.trade_date, security and (security.listing_id, security.quantity),
        entry.split_from, entry.split_to, tuple((leg.currency, leg.amount) for leg in main),
    )


def _check_single_opening(entry: Entry, existing: list[Entry]) -> None:
    def opened(e: Entry) -> set:
        return {leg.listing_id or leg.currency for leg in e.legs}

    if entry.type == "OPENING" and any(e.type == "OPENING" and opened(e) & opened(entry) for e in existing):
        raise Problem(
            409, "opening_exists", "Ese saldo inicial ya está registrado",
            "Corrige el existente en lugar de agregar otro",
        )


def _capture(db: Session, data: TransactionInput) -> Entry:
    listing = db.get(Listing, data.listing_id) if data.listing_id else None
    if data.listing_id and listing is None:
        raise invalid({"listing_id": "No existe este ETF"})
    entry = build_entry(data, listing.currency if listing else None)
    if data.trade_date > today(db):
        raise invalid({"trade_date": "No puede ser una fecha futura"})
    if data.evidence_ids and not all_visible(db, data.evidence_ids):
        raise invalid({"evidence_ids": "No existe esta evidencia"})
    return entry


def _replay(db: Session, entries: list[Entry]) -> dict:
    try:
        return replay(entries)
    except InsufficientPosition as error:
        listing = db.get(Listing, error.listing_id)
        raise Problem(
            422, "insufficient_position", "No hay títulos suficientes en esta cuenta",
            f"Al {error.day:%d/%m/%Y} hay {to_text(error.available)} títulos de {listing.ticker} "
            f"y la venta requiere {to_text(error.requested)}.",
        ) from error


def _effect(db: Session, account_id: uuid.UUID, additions: list[Entry], before, after) -> dict[str, Any]:
    legs = [leg for entry in reversed(additions) for leg in entry.legs]
    positions = []
    for listing_id in dict.fromkeys(leg.listing_id for leg in legs if leg.listing_id):
        listing = db.get(Listing, listing_id)
        old, new = (state[0].get((account_id, listing_id), Holding()) for state in (before, after))
        positions.append({
            "listing_id": str(listing_id), "ticker": listing.ticker, "market": listing.market,
            "currency": listing.currency,
            "quantity_before": to_text(old.quantity), "quantity_after": to_text(new.quantity),
            "cost_before": None if old.cost is None else to_text(old.cost),
            "cost_after": None if new.cost is None else to_text(new.cost),
        })
    cash = []
    for currency in dict.fromkeys(leg.currency for leg in legs if leg.currency):
        old, new = (state[1].get((account_id, currency), CashBalance()) for state in (before, after))
        cash.append({"currency": currency, "total_before": to_text(old.total), "total_after": to_text(new.total)})
    return {"positions": positions, "cash": cash}


def _warnings(effect: dict[str, Any], entry: Entry | None) -> list[str]:
    warnings = [
        f"El efectivo en {c['currency']} quedaría negativo. Revisa si falta un depósito o saldo inicial"
        for c in effect["cash"] if c["total_after"].startswith("-")
    ]
    if entry and entry.type == "OPENING" and entry.security and entry.security.cost_amount is None:
        warnings.append("Sin el costo inicial verás el valor del ETF, pero no su ganancia")
    if entry and entry.type == "SPLIT" and effect["positions"][0]["quantity_before"] == "0":
        warnings.append("No tienes títulos de este ETF en esta cuenta")
    return warnings


def _prepare(db: Session, account_id: uuid.UUID, payload: dict[str, Any]) -> Prepared:
    if db.get(Account, account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    existing = load_entries(db, account_id)
    additions: list[Entry] = []
    entry = None
    evidence_ids: list[uuid.UUID] = []

    if correction := payload["correction"]:
        original_id = uuid.UUID(correction["original_id"])
        additions.append(corrections.reverse(db, original_id, correction["reason"]).stored(uuid.uuid4(), NEXT))
    if payload["transaction"]:
        data = TransactionInput.model_validate(payload["transaction"])
        entry = _capture(db, data).stored(uuid.uuid4(), NEXT + 1)
        evidence_ids = data.evidence_ids or []

    # Sin el original que se corrige, para no confundirlo con un duplicado
    current = effective([*existing, *additions])
    duplicates = []
    if entry:
        _check_single_opening(entry, current)
        duplicates = [e.id for e in current if _signature(e) == _signature(entry)]
        additions.append(entry)

    everything = [*existing, *additions]
    before = replay(existing), cash_balances(existing)
    after = _replay(db, everything), cash_balances(everything)
    effect = _effect(db, account_id, additions, before, after)
    return Prepared(additions, effect, _warnings(effect, entry), duplicates, evidence_ids)


def _create(ctx: Context, db: Session, account_id: uuid.UUID, payload: dict[str, Any]) -> DraftOut:
    prepared = _prepare(db, account_id, payload)
    draft = TransactionDraft(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, account_id=account_id, payload=payload,
        effect=prepared.effect, warnings=prepared.warnings, possible_duplicates=prepared.duplicates,
        status="pending", expires_at=datetime.now(UTC) + LIFETIME,
    )
    db.add(draft)
    db.flush()
    return DraftOut.model_validate(draft)


def create(ctx: Context, data: TransactionInput) -> DraftOut:
    payload = {"transaction": data.model_dump(mode="json", exclude_none=True), "correction": None}
    with ctx.tx() as db:
        return _create(ctx, db, data.account_id, payload)


def create_correction(ctx: Context, original_id: uuid.UUID, data: CorrectionInput) -> DraftOut:
    with ctx.tx() as db:
        account_id = corrections.original_account(db, original_id)
        if data.replacement and data.replacement.account_id != account_id:
            raise invalid({"replacement.account_id": "Debe ser la misma cuenta del movimiento original"})
        payload = {
            "transaction": data.replacement and data.replacement.model_dump(mode="json", exclude_none=True),
            "correction": {"original_id": str(original_id), "reason": data.reason},
        }
        return _create(ctx, db, account_id, payload)


def _pending(db: Session, draft_id: uuid.UUID) -> TransactionDraft:
    """Bloquea la cuenta y relee el borrador, de modo que dos confirmaciones ocurran una después de otra."""
    account_id = db.scalar(select(TransactionDraft.account_id).where(TransactionDraft.id == draft_id))
    if account_id is None:
        raise not_found("el borrador")
    lock(db, account_id)
    draft = db.scalars(select(TransactionDraft).where(TransactionDraft.id == draft_id)).one()
    if draft.status == "discarded":
        raise Problem(409, "draft_discarded", "Este borrador fue descartado")
    if draft.status == "pending" and draft.expires_at <= datetime.now(UTC):
        raise Problem(409, "draft_expired", "La vista previa venció. Captura el movimiento de nuevo")
    return draft


def _insert(db: Session, ctx: Context, entry: Entry, replaces_id: uuid.UUID | None) -> None:
    db.add(
        Transaction(
            id=entry.id, workspace_id=ctx.workspace_id, account_id=entry.account_id, type=entry.type,
            trade_date=entry.trade_date, settlement_date=entry.settlement_date,
            fx_to_base=entry.fx_to_base, fx_date=entry.fx_date, fx_source=entry.fx_source,
            split_from=entry.split_from, split_to=entry.split_to, reverses_id=entry.reverses_id,
            replaces_id=replaces_id, source="manual", note=entry.note, recorded_by=ctx.user_id,
            legs=[
                TransactionLeg(
                    id=uuid.uuid4(), workspace_id=ctx.workspace_id, position=n, kind=leg.kind, category=leg.category,
                    listing_id=leg.listing_id, quantity=leg.quantity, currency=leg.currency, amount=leg.amount,
                    cost_amount=leg.cost_amount,
                )
                for n, leg in enumerate(entry.legs)
            ],
        )
    )
    # Uno por uno, para que la secuencia siga el orden de registro
    db.flush()


def confirm(ctx: Context, draft_id: uuid.UUID, accept_duplicates: bool) -> TransactionOut:
    with ctx.tx() as db:
        draft = _pending(db, draft_id)
        if draft.status == "pending":
            prepared = _prepare(db, draft.account_id, draft.payload)
            if prepared.duplicates and not accept_duplicates:
                raise Problem(
                    409, "possible_duplicate", "Ya existe un movimiento igual",
                    "Confírmalo solo si de verdad ocurrió dos veces.",
                )
            correction = draft.payload["correction"]
            replaced = uuid.UUID(correction["original_id"]) if correction else None
            for entry in prepared.additions:
                _insert(db, ctx, entry, None if entry.type == "REVERSAL" else replaced)
            result_id = prepared.additions[-1].id
            db.add_all(
                TransactionEvidence(transaction_id=result_id, evidence_id=e, workspace_id=ctx.workspace_id)
                for e in prepared.evidence_ids
            )
            # Una reversa conserva la fecha del original, así que también cuenta
            mark_for_review(db, draft.account_id, min(e.trade_date for e in prepared.additions))
            draft.status, draft.transaction_id = "confirmed", result_id
            audit.record(db, ctx, "transaction.correct" if correction else "transaction.confirm", result_id)
            db.flush()
            db.expire_all()
        query = (
            select(Transaction)
            .options(selectinload(Transaction.legs).options(joinedload(TransactionLeg.listing)))
            .where(Transaction.id == draft.transaction_id)
        )
        return present(db, db.scalars(query))[0]


def discard(ctx: Context, draft_id: uuid.UUID) -> None:
    with ctx.tx() as db:
        draft = _pending(db, draft_id)
        if draft.status == "confirmed":
            raise Problem(409, "draft_confirmed", "Este borrador ya fue confirmado")
        draft.status = "discarded"
