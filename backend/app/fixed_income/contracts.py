"""Contratos a plazo: borradores, condiciones y consulta. Todo movimiento entra por ledger/drafts.py (R6 de 002)."""

import dataclasses
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Problem, invalid, not_found
from app.evidence.models import TransactionEvidence
from app.evidence.service import all_visible
from app.fixed_income import rates
from app.fixed_income import terms as contract_terms
from app.fixed_income.models import Contract, ContractTerms
from app.fixed_income.principal import STARTS, Principal, track
from app.fixed_income.schedule import MAX_DATES, Payment, Terms, plan, propose_dates
from app.fixed_income.schemas import (
    ContractInput,
    ContractOut,
    ScheduleInput,
    ScheduleOut,
    TermsInput,
    TermsModel,
    present_items,
)
from app.fixed_income.terms import Known
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger import corrections, drafts
from app.ledger.drafts import NEXT, Capture, Prepared
from app.ledger.entries import Entry, effective
from app.ledger.models import Account, TransactionDraft
from app.ledger.queries import load_entries
from app.ledger.schemas import DraftOut, TransactionInput

CONTRACT_TYPES = ("PLACEMENT", "OPENING", "INTEREST", "REDEMPTION", "REVERSAL")
ZERO = Decimal(0)


def _check(product: str, terms: Terms, opening_date: date | None, prefix: str = "terms.") -> None:
    dates, errors = terms.payment_dates, {}
    if not 0 < terms.annual_rate <= 1:
        errors[f"{prefix}annual_rate"] = "Debe ser una fracción mayor que 0 y hasta 1: 0.10 significa 10 %"
    if product == "PRLV" and len(dates) != 1:
        errors[f"{prefix}payment_dates"] = "Un PRLV tiene una sola fecha: el vencimiento"
    elif len(dates) > MAX_DATES:
        errors[f"{prefix}payment_dates"] = f"Son más de {MAX_DATES} fechas"
    elif list(dates) != sorted(set(dates)):
        errors[f"{prefix}payment_dates"] = "Deben ir en orden y sin repetirse"
    elif dates[0] <= terms.start_date:
        errors[f"{prefix}payment_dates"] = "Deben ser posteriores al inicio"
    if opening_date and not errors and not terms.start_date < opening_date < terms.maturity:
        errors["opening_date"] = "Debe ser posterior al inicio y anterior al vencimiento"
    if errors:
        raise invalid(errors)


def propose(db: Session, data: ScheduleInput) -> ScheduleOut:
    """Fechas e importes estimados para prellenar la captura. No guarda nada."""
    if data.principal <= 0:
        raise invalid({"principal": "Debe ser mayor que 0"})
    if data.maturity_date <= data.start_date:
        raise invalid({"maturity_date": "Debe ser posterior al inicio"})
    dates = data.payment_dates or propose_dates(data.product, data.start_date, data.maturity_date)
    if dates[-1] != data.maturity_date:
        raise invalid({"payment_dates": "La última debe ser el vencimiento"})
    terms = Terms(data.annual_rate, data.start_date, tuple(dates), data.interest_basis, data.withholding_basis)
    _check(data.product, terms, data.opening_date, prefix="")
    changes = [(data.opening_date or data.start_date, data.principal)]
    return ScheduleOut.of(
        data.currency, plan(terms, changes, data.opening_date, [], rates.by_year(db), as_of=today(db))
    )


# Registro


def _check_alias(alias: str, contract_id: uuid.UUID, others: dict[uuid.UUID, Known], entries: list[Entry]) -> None:
    """Un contrato revertido por completo libera su nombre."""
    in_force = track(entries)
    if any(k.alias.lower() == alias.lower() for i, k in others.items() if i != contract_id and i in in_force):
        raise invalid({"alias": "Ya tienes un contrato con este nombre en la cuenta"})


def _same_contract(db: Session, new: Known, principal: Decimal, entries: list[Entry]) -> list[uuid.UUID]:
    """Contratación o corte de cada contrato igual."""
    def signature(k: Known, initial: Decimal) -> tuple:
        return k.product, k.terms.start_date, k.terms.maturity, k.terms.annual_rate, initial

    known, state = contract_terms.current(db, account_id=new.account_id), track(entries)
    same = {i for i, p in state.items() if signature(known[i], p.initial) == signature(new, principal)}
    return [e.id for e in effective(entries) if e.type in STARTS and e.contract_id in same]


def _named(prefix: str = "", **names: str):
    return lambda field: names.get(field, prefix + field)


def _captured(db: Session, contract: Known, position: int, name, evidence_ids, **fields) -> Capture:
    """Valida un movimiento del contrato y nombra sus errores como en la solicitud."""
    given = {k: v for k, v in fields.items() if v is not None}
    data = TransactionInput(account_id=contract.account_id, contract_id=contract.id, **given)
    try:
        entry = drafts.capture(db, data, contract)
    except Problem as problem:
        if problem.fields:
            raise invalid({name(field): message for field, message in problem.fields.items()}) from problem
        raise
    return Capture(entry.stored(uuid.uuid4(), NEXT + position), evidence_ids=evidence_ids, name=name)


def _prepare_contract(db: Session, contract_id: uuid.UUID, data: ContractInput) -> tuple[Known, Prepared]:
    if db.get(Account, data.account_id) is None:
        raise invalid({"account_id": "No existe esta cuenta"})
    terms = data.terms.value()
    _check(data.product, terms, data.opening_date)
    evidence_ids = tuple(data.evidence_ids or ())
    if evidence_ids and not all_visible(db, list(evidence_ids)):
        raise invalid({"evidence_ids": "No existe esta evidencia"})
    contract = Known(contract_id, data.account_id, data.product, data.currency, data.alias, data.last4, terms)
    existing = load_entries(db, data.account_id)
    _check_alias(data.alias, contract_id, contract_terms.current(db, account_id=data.account_id), existing)

    if data.opening_date:
        start = {"type": "OPENING", "trade_date": data.opening_date}
        name = _named(trade_date="opening_date")
    else:
        start = {"type": "PLACEMENT", "trade_date": terms.start_date}
        name = _named(trade_date="terms.start_date")
    captures = [_captured(db, contract, 1, name, evidence_ids, principal=data.principal, note=data.note, **start)]
    captures += [
        _captured(db, contract, n + 2, _named(f"payments.{n}."), evidence_ids, **payment.model_dump())
        for n, payment in enumerate(data.payments)
    ]
    prepared = drafts.prepare(db, data.account_id, [], captures, contract)
    prepared.duplicates = _same_contract(db, contract, data.principal, existing)
    return contract, prepared


def _prepare_terms(
    db: Session, contract_id: uuid.UUID, account_id: uuid.UUID, data: TermsInput
) -> tuple[Known, Prepared]:
    """No modifica pagos. Si cambia el inicio, corrige la fecha de la contratación en la misma confirmación."""
    known = contract_terms.current(db, account_id=account_id)
    entries = load_entries(db, account_id)
    if contract_id not in track(entries):
        raise not_found("el contrato")
    terms = data.terms.value()
    _check(known[contract_id].product, terms, None)
    if terms.start_date > today(db):
        raise invalid({"terms.start_date": "No puede ser una fecha futura"})
    _check_alias(data.alias, contract_id, known, entries)
    contract = dataclasses.replace(known[contract_id], alias=data.alias, last4=data.last4, terms=terms)

    reversals, captures = [], []
    start = next(e for e in effective(entries) if e.contract_id == contract_id and e.type in STARTS)
    if start.type == "PLACEMENT" and start.trade_date != terms.start_date:
        reversals.append(corrections.reverse(db, start.id, data.reason).stored(uuid.uuid4(), NEXT))
        moved = dataclasses.replace(start, trade_date=terms.start_date, settlement_date=terms.start_date)
        links = select(TransactionEvidence.evidence_id).where(TransactionEvidence.transaction_id == start.id)
        captures.append(
            Capture(
                moved.stored(uuid.uuid4(), NEXT + 1), start.id, tuple(db.scalars(links)),
                _named(trade_date="terms.start_date"),
            )
        )
    return contract, drafts.prepare(db, account_id, reversals, captures, contract)


def create(ctx: Context, data: ContractInput) -> DraftOut:
    with ctx.tx() as db:
        _, prepared = _prepare_contract(db, uuid.uuid4(), data)
        payload = {"contract": data.model_dump(mode="json", exclude_none=True)}
        return drafts.store(ctx, db, data.account_id, payload, prepared)


def change_terms(ctx: Context, contract_id: uuid.UUID, data: TermsInput) -> DraftOut:
    with ctx.tx() as db:
        contract = db.get(Contract, contract_id)
        if contract is None:
            raise not_found("el contrato")
        _, prepared = _prepare_terms(db, contract_id, contract.account_id, data)
        payload = {"terms": data.model_dump(mode="json", exclude_none=True)}
        return drafts.store(ctx, db, contract.account_id, payload, prepared, contract_id)


def _add_terms(ctx: Context, db: Session, contract: Known, reason: str | None) -> None:
    terms = contract.terms
    db.add(
        ContractTerms(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, contract_id=contract.id, alias=contract.alias,
            last4=contract.last4, annual_rate=terms.annual_rate, start_date=terms.start_date,
            payment_dates=list(terms.payment_dates), interest_basis=terms.interest_basis,
            withholding_basis=terms.withholding_basis, reason=reason, recorded_by=ctx.user_id,
        )
    )
    db.flush()


def _register(ctx: Context, db: Session, draft: TransactionDraft, accept_duplicates: bool) -> uuid.UUID:
    if "contract" in draft.payload:
        data = ContractInput.model_validate(draft.payload["contract"])
        contract, prepared = _prepare_contract(db, uuid.uuid4(), data)
        db.add(
            Contract(
                id=contract.id, workspace_id=ctx.workspace_id, account_id=contract.account_id,
                product=contract.product, currency=contract.currency,
            )
        )
        db.flush()
        reason, action = None, "contract.create"
    else:
        data = TermsInput.model_validate(draft.payload["terms"])
        contract, prepared = _prepare_terms(db, draft.contract_id, draft.account_id, data)
        reason, action = data.reason, "contract.terms"
    _add_terms(ctx, db, contract, reason)
    drafts.commit(ctx, db, draft.account_id, prepared, accept_duplicates)
    audit.record(db, ctx, action, contract.id)
    return contract.id


def confirm(ctx: Context, draft_id: uuid.UUID, accept_duplicates: bool) -> ContractOut:
    with ctx.tx() as db:
        draft = drafts.pending(db, draft_id)
        if "transaction" in draft.payload:
            raise not_found("el borrador")
        if draft.status == "pending":
            draft.contract_id = _register(ctx, db, draft, accept_duplicates)
            draft.status = "confirmed"
            db.flush()
        found = [c for c in every(db, None, draft.account_id) if c.id == draft.contract_id]
        if not found:
            # Repetir la confirmación de un contrato que después se canceló por completo
            raise Problem(409, "contract_cancelled", "Este contrato fue cancelado")
        return found[0]


# Consulta


def to_payment(entry: Entry) -> Payment:
    def total(category: str) -> Decimal:
        return sum((leg.amount for leg in entry.legs if leg.kind == "CASH" and leg.category == category), ZERO)

    return Payment(
        trade_date=entry.trade_date, scheduled_date=entry.scheduled_date, principal=total("principal"),
        gross=total("income"), withholding=-total("withholding"), id=entry.id,
    )


def _present(contract: Known, state: Principal, payments: list[Payment], by_year, as_of: date) -> ContractOut:
    result = plan(contract.terms, state.changes, state.opened_on, payments, by_year, as_of)
    principal = state.current
    status = "finished" if not principal else "overdue" if as_of > contract.terms.maturity else "active"
    return ContractOut(
        id=contract.id, account_id=contract.account_id, product=contract.product, alias=contract.alias,
        masked_number=f"••••{contract.last4}" if contract.last4 else None, currency=contract.currency, status=status,
        principal=principal, initial_principal=state.initial, terms=TermsModel.of(contract.terms),
        maturity_date=contract.terms.maturity, history_complete=state.opened_on is None,
        accrued_interest=result.accrued, missing=[str(y) for y in result.missing],
        schedule=present_items(result.items),
    )


def every(
    db: Session, as_of: date | None = None, account_id: uuid.UUID | None = None, status: str | None = None,
    loaded: list[Entry] | None = None,
) -> list[ContractOut]:
    """Contratos a una fecha, sin los revertidos. Primero los que vencen antes.

    `loaded` evita leer el libro otra vez cuando quien llama ya lo tiene.
    """
    as_of = as_of or today(db)
    entries = load_entries(db, account_id, CONTRACT_TYPES) if loaded is None else loaded
    entries = [e for e in entries if e.contract_id]
    states = track(entries, as_of)
    if not states:
        return []
    payments: dict[uuid.UUID, list[Payment]] = {contract_id: [] for contract_id in states}
    for entry in effective(entries, as_of):
        if entry.type not in STARTS:
            payments[entry.contract_id].append(to_payment(entry))
    known, by_year = contract_terms.current(db, states.keys()), rates.by_year(db)
    found = [_present(known[i], state, payments[i], by_year, as_of) for i, state in states.items()]
    return sorted(
        (c for c in found if status in (None, c.status)), key=lambda c: (c.maturity_date, c.alias.lower(), str(c.id))
    )
