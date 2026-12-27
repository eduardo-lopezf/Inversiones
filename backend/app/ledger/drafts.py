"""Única puerta de entrada al libro: borrador con vista previa y confirmación (research.md R5).

Un borrador registra uno o varios movimientos de una cuenta, todos o ninguno. Los de contratos y condiciones los
arma fixed_income/contracts.py con las mismas piezas: prepare, store, pending y commit.
"""

import uuid
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.audit import service as audit
from app.catalog.models import Listing
from app.core.decimals import to_text
from app.core.errors import Problem, invalid, not_found
from app.evidence.models import TransactionEvidence
from app.evidence.service import all_visible
from app.fixed_income import terms as contract_terms
from app.fixed_income.principal import (
    AlreadyStarted,
    ContractError,
    InsufficientPrincipal,
    Principal,
    track,
)
from app.fixed_income.terms import Known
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
from app.trading.checks import check_fill
from app.trading.locks import lock_orders

LIFETIME = timedelta(hours=24)
CHARGES = {"fee", "vat", "withholding"}
# Los movimientos por registrar van después de los existentes del mismo día
NEXT = 2**62


@dataclass(frozen=True)
class Capture:
    """Un movimiento por registrar y cómo se llama cada dato suyo en la solicitud."""

    entry: Entry
    replaces_id: uuid.UUID | None = None
    evidence_ids: tuple[uuid.UUID, ...] = ()
    name: Callable[[str], str] = str


@dataclass
class Prepared:
    reversals: list[Entry]
    captures: list[Capture]
    effect: dict[str, Any]
    warnings: list[str]
    duplicates: list[uuid.UUID] = field(default_factory=list)
    # Diferencias con la orden aprobada
    deviations: list[str] = field(default_factory=list)

    @property
    def additions(self) -> list[Entry]:
        return [*self.reversals, *(c.entry for c in self.captures)]


def _signature(entry: Entry) -> tuple:
    """Cuenta, tipo, fecha, listado o contrato, cantidad e importe. Las comisiones no distinguen un duplicado."""
    cash = [leg for leg in entry.legs if leg.kind == "CASH"]
    main = [leg for leg in cash if leg.category not in CHARGES] or cash
    security = entry.security
    return (
        entry.type, entry.trade_date, entry.contract_id, security and (security.listing_id, security.quantity),
        entry.split_from, entry.split_to, tuple((leg.currency, leg.amount) for leg in main),
    )


def _check_single_opening(entry: Entry, existing: list[Entry]) -> None:
    def opened(e: Entry) -> set:
        return {leg.listing_id or leg.currency for leg in e.legs}

    # El corte de un contrato es otra cosa: principal.track exige que sea uno solo
    openings = [e for e in existing if e.type == "OPENING" and not e.contract_id]
    if entry.type == "OPENING" and not entry.contract_id and any(opened(e) & opened(entry) for e in openings):
        raise Problem(
            409, "opening_exists", "Ese saldo inicial ya está registrado",
            "Corrige el existente en lugar de agregar otro",
        )


def capture(db: Session, data: TransactionInput, contract: Known | None = None) -> Entry:
    """Valida un movimiento por sí mismo. `contract` se indica cuando todavía no está registrado."""
    listing = db.get(Listing, data.listing_id) if data.listing_id else None
    if data.listing_id and listing is None:
        raise invalid({"listing_id": "No existe este ETF"})
    if data.contract_id and contract is None:
        contract = contract_terms.current(db, {data.contract_id}).get(data.contract_id)
        if contract is None or contract.account_id != data.account_id:
            raise invalid({"contract_id": "No existe este contrato en la cuenta"})
    entry = build_entry(data, listing.currency if listing else contract.currency if contract else None)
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


def _track(entries: list[Entry], known: Mapping[uuid.UUID, Known]) -> dict[uuid.UUID, Principal]:
    try:
        return track(entries)
    except ContractError as error:
        contract = known[error.contract_id]
        if isinstance(error, InsufficientPrincipal):
            raise Problem(
                422, "insufficient_principal", "El contrato no tiene ese capital",
                f"Al {error.day:%d/%m/%Y}, {contract.alias} tiene {to_text(error.available)} {contract.currency} "
                f"y la devolución es de {to_text(error.requested)}.",
            ) from error
        if isinstance(error, AlreadyStarted):
            raise Problem(
                409, "contract_started", "Este contrato ya tiene su contratación o saldo inicial",
                "Corrige el existente en lugar de agregar otro",
            ) from error
        raise Problem(
            422, "payment_before_start", "Un pago no puede ser anterior al inicio de su contrato",
            f"{contract.alias} tiene un pago del {error.day:%d/%m/%Y} sin contratación o corte anterior. "
            "Corrige primero ese pago.",
        ) from error


def _check_terms(
    entries: list[Entry], captures: list[Capture], known: Mapping[uuid.UUID, Known], state: dict[uuid.UUID, Principal]
) -> None:
    """Cada movimiento vigente respeta las condiciones de su contrato, sean las actuales o las propuestas."""
    names = {c.entry.id: c.name for c in captures}
    for entry in entries:
        contract = known.get(entry.contract_id)
        if contract is None:
            continue
        terms, day = contract.terms, entry.scheduled_date
        field_name = names.get(entry.id)
        if entry.type == "PLACEMENT" and entry.trade_date != terms.start_date:
            # Solo ocurre al corregir la contratación: las condiciones mueven la suya
            raise invalid({(field_name or str)("trade_date"): "Es la fecha de inicio. Cámbiala en el contrato"})
        if entry.type == "OPENING" and not terms.start_date < entry.trade_date < terms.maturity:
            message = "El corte debe ser posterior al inicio y anterior al vencimiento"
            raise invalid({field_name("trade_date") if field_name else "terms.start_date": message})
        if day is None:
            continue
        opened_on = state[entry.contract_id].opened_on
        if day not in terms.payment_dates:
            if field_name is None:
                message = f"El {day:%d/%m/%Y} ya tiene un pago. Corrige primero ese pago"
                raise invalid({"terms.payment_dates": message})
            raise invalid({field_name("scheduled_date"): "No es una fecha de pago de este contrato"})
        if opened_on and day <= opened_on:
            raise invalid({(field_name or str)("scheduled_date"): "Es anterior al corte de este contrato"})


def _effect(
    db: Session, account_id: uuid.UUID, additions: list[Entry], before, after, known: Mapping[uuid.UUID, Known],
    touched: list[uuid.UUID], proposed: Known | None,
) -> dict[str, Any]:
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
    for currency in dict.fromkeys(leg.currency for leg in legs if leg.kind == "CASH"):
        old, new = (state[1].get((account_id, currency), CashBalance()) for state in (before, after))
        cash.append({"currency": currency, "total_before": to_text(old.total), "total_after": to_text(new.total)})
    contracts = []
    for contract_id in touched:
        is_new = proposed is not None and proposed.id == contract_id and contract_id not in before[2]
        mine = [leg for e in additions if e.contract_id == contract_id for leg in e.legs]

        def total(category, mine=mine):
            return sum((leg.amount for leg in mine if leg.category == category), Decimal(0))

        found = (state[2].get(contract_id) for state in (before, after))
        old, new = (principal.current if principal else Decimal(0) for principal in found)
        contracts.append({
            "contract_id": None if is_new else str(contract_id), "alias": known[contract_id].alias,
            "currency": known[contract_id].currency,
            "principal_before": to_text(old), "principal_after": to_text(new),
            "interest": to_text(total("income")), "withholding": to_text(-total("withholding")),
        })
    return {"positions": positions, "cash": cash, "contracts": contracts}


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


def _same_date(entry: Entry) -> tuple | None:
    return entry.scheduled_date and (entry.contract_id, entry.scheduled_date)


def _duplicates(captures: list[Capture], current: list[Entry]) -> list[uuid.UUID]:
    """Movimientos iguales, y pagos para una fecha programada que ya tiene uno."""
    signatures = {_signature(c.entry) for c in captures}
    dates = {_same_date(c.entry) for c in captures} - {None}
    return [e.id for e in current if _signature(e) in signatures or _same_date(e) in dates]


def prepare(
    db: Session, account_id: uuid.UUID, reversals: list[Entry], captures: list[Capture], proposed: Known | None = None
) -> Prepared:
    """Comprueba la cuenta completa como quedaría. `proposed`: contrato nuevo o con condiciones nuevas."""
    existing = load_entries(db, account_id)
    # Sin el original que se corrige, para no confundirlo con un duplicado
    current = effective([*existing, *reversals])
    for item in captures:
        _check_single_opening(item.entry, current)

    additions = [*reversals, *(c.entry for c in captures)]
    everything = [*existing, *additions]
    in_use = {e.contract_id for e in everything if e.contract_id}
    known = contract_terms.current(db, in_use) if in_use else {}
    if proposed:
        known[proposed.id] = proposed
    before = replay(existing), cash_balances(existing), track(existing)
    after = _replay(db, everything), cash_balances(everything), _track(everything, known)
    _check_terms(effective(everything), captures, known, after[2])

    touched = dict.fromkeys(e.contract_id for e in additions if e.contract_id)
    if proposed:
        touched.setdefault(proposed.id)
    effect = _effect(db, account_id, additions, before, after, known, list(touched), proposed)
    warnings = _warnings(effect, captures[-1].entry if captures else None)
    repeated = Counter(filter(None, (_same_date(c.entry) for c in captures)))
    warnings += [
        f"Hay más de un pago para el {day:%d/%m/%Y}" for (_, day), times in repeated.items() if times > 1
    ]
    return Prepared(reversals, captures, effect, warnings, _duplicates(captures, current))


def _prepare(db: Session, account_id: uuid.UUID, payload: dict[str, Any]) -> Prepared:
    if db.get(Account, account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    data = TransactionInput.model_validate(payload["transaction"]) if payload["transaction"] else None
    reversals, original = [], None
    if correction := payload["correction"]:
        original = corrections.reverse(db, uuid.UUID(correction["original_id"]), correction["reason"])
        reversals.append(original.stored(uuid.uuid4(), NEXT))
    corrections.check_start(data, original)
    captures, deviations = [], []
    if data:
        if original and data.type in ("BUY", "SELL") and data.order_id is None:
            # Corregir una ejecución no la separa de su orden
            data = data.model_copy(update={"order_id": original.order_id})
        entry = capture(db, data)
        if entry.order_id:
            deviations = check_fill(db, entry.order_id, entry, original and original.reverses_id)
        captures.append(
            Capture(
                entry.stored(uuid.uuid4(), NEXT + 1), original and original.reverses_id,
                tuple(data.evidence_ids or ()),
            )
        )
    prepared = prepare(db, account_id, reversals, captures)
    prepared.deviations = deviations
    return prepared


def store(
    ctx: Context, db: Session, account_id: uuid.UUID, payload: dict[str, Any], prepared: Prepared,
    contract_id: uuid.UUID | None = None,
) -> DraftOut:
    draft = TransactionDraft(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, account_id=account_id, payload=payload,
        effect=prepared.effect, warnings=prepared.warnings, deviations=prepared.deviations,
        possible_duplicates=prepared.duplicates,
        status="pending", expires_at=datetime.now(UTC) + LIFETIME, contract_id=contract_id,
    )
    db.add(draft)
    db.flush()
    return DraftOut.model_validate(draft)


def _create(ctx: Context, db: Session, account_id: uuid.UUID, payload: dict[str, Any]) -> DraftOut:
    return store(ctx, db, account_id, payload, _prepare(db, account_id, payload))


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


def pending(db: Session, draft_id: uuid.UUID, form: str | None = None) -> TransactionDraft:
    """Bloquea la cuenta y relee el borrador, de modo que dos confirmaciones ocurran una después de otra.

    Cada ruta confirma solo borradores de su propia forma.
    """
    account_id = db.scalar(select(TransactionDraft.account_id).where(TransactionDraft.id == draft_id))
    if account_id is None:
        raise not_found("el borrador")
    lock(db, account_id)
    draft = db.scalars(select(TransactionDraft).where(TransactionDraft.id == draft_id)).one()
    if form and form not in draft.payload:
        raise not_found("el borrador")
    if draft.status == "discarded":
        raise Problem(409, "draft_discarded", "Este borrador fue descartado")
    if draft.status == "pending" and draft.expires_at <= datetime.now(UTC):
        raise Problem(409, "draft_expired", "La vista previa venció. Captura los datos de nuevo")
    return draft


def _insert(db: Session, ctx: Context, entry: Entry, replaces_id: uuid.UUID | None) -> None:
    db.add(
        Transaction(
            id=entry.id, workspace_id=ctx.workspace_id, account_id=entry.account_id, type=entry.type,
            trade_date=entry.trade_date, settlement_date=entry.settlement_date,
            fx_to_base=entry.fx_to_base, fx_date=entry.fx_date, fx_source=entry.fx_source,
            split_from=entry.split_from, split_to=entry.split_to, reverses_id=entry.reverses_id,
            replaces_id=replaces_id, contract_id=entry.contract_id, scheduled_date=entry.scheduled_date,
            order_id=entry.order_id,
            source="manual", note=entry.note, recorded_by=ctx.user_id,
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


def commit(ctx: Context, db: Session, account_id: uuid.UUID, prepared: Prepared, accept_duplicates: bool) -> None:
    """Escribe en el libro todo lo preparado, dentro de la transacción de quien llama."""
    if prepared.duplicates and not accept_duplicates:
        raise Problem(
            409, "possible_duplicate", "Ya existe un registro igual o para la misma fecha",
            "Confírmalo solo si de verdad ocurrió dos veces.",
        )
    for entry in prepared.reversals:
        _insert(db, ctx, entry, None)
    for item in prepared.captures:
        _insert(db, ctx, item.entry, item.replaces_id)
        db.add_all(
            TransactionEvidence(transaction_id=item.entry.id, evidence_id=e, workspace_id=ctx.workspace_id)
            for e in item.evidence_ids
        )
    if prepared.additions:
        # Una reversa conserva la fecha del original, así que también cuenta
        mark_for_review(db, account_id, min(e.trade_date for e in prepared.additions))


def confirm(ctx: Context, draft_id: uuid.UUID, accept_duplicates: bool) -> TransactionOut:
    with ctx.tx() as db:
        # Una ejecución, o su corrección, cambia lo que las órdenes apartan y consumen
        lock_orders(db, ctx.workspace_id)
        draft = pending(db, draft_id, "transaction")
        if draft.status == "pending":
            prepared = _prepare(db, draft.account_id, draft.payload)
            commit(ctx, db, draft.account_id, prepared, accept_duplicates)
            result_id = prepared.additions[-1].id
            draft.status, draft.transaction_id = "confirmed", result_id
            action = "transaction.correct" if draft.payload["correction"] else "transaction.confirm"
            audit.record(db, ctx, action, result_id)
            for order_id in {e.order_id for e in prepared.additions if e.order_id}:
                audit.record(db, ctx, "order.fill", order_id)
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
        draft = pending(db, draft_id)
        if draft.status == "confirmed":
            raise Problem(409, "draft_confirmed", "Este borrador ya fue confirmado")
        draft.status = "discarded"
