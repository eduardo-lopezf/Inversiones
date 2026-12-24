"""Constancias anuales: un dato observado que se compara con el libro y nunca lo modifica (research.md R9 de 002)."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import invalid
from app.evidence.service import all_visible
from app.fixed_income import terms
from app.fixed_income.contracts import CONTRACT_TYPES
from app.fixed_income.interest import add_up, received
from app.fixed_income.models import TaxCertificate
from app.fixed_income.principal import track
from app.fixed_income.schemas import CertificateInput, CertificateOut, InterestAmounts
from app.identity.context import Context
from app.identity.workspace import today
from app.ledger import accounts
from app.ledger.models import Account
from app.ledger.queries import load_entries


def _incomplete(db: Session) -> set[tuple[uuid.UUID, int]]:
    """Cuentas y años en los que un contrato pudo pagar antes de su fecha de corte, sin que esté registrado."""
    states = track([e for e in load_entries(db, types=CONTRACT_TYPES) if e.contract_id])
    opened = {i: s.opened_on for i, s in states.items() if s.opened_on}
    known = terms.current(db, opened.keys())
    return {
        (known[i].account_id, year)
        for i, cut in opened.items() for year in range(known[i].terms.start_date.year, cut.year + 1)
    }


def every(db: Session) -> list[CertificateOut]:
    """La más reciente por cuenta y año. Primero el último año."""
    c = TaxCertificate
    query = select(c).ext(distinct_on(c.account_id, c.year)).order_by(c.account_id, c.year, c.recorded_at.desc(), c.id)
    rows = list(db.scalars(query))
    if not rows:
        return []
    recorded, incomplete = add_up(received(db), lambda r: (r.account_id, r.year)), _incomplete(db)
    aliases = {a.id: a.alias.lower() for a in accounts.every(db)}
    nothing = InterestAmounts.of(Decimal(0), Decimal(0))
    found = []
    for row in rows:
        ours = recorded.get((row.account_id, row.year), nothing)
        found.append(
            CertificateOut(
                id=row.id, account_id=row.account_id, year=row.year, currency=row.currency,
                nominal_interest=row.nominal_interest, withholding=row.withholding,
                recorded_interest=ours.gross, recorded_withholding=ours.withholding,
                interest_difference=row.nominal_interest - ours.gross,
                withholding_difference=row.withholding - ours.withholding,
                history_complete=(row.account_id, row.year) not in incomplete, evidence_id=row.evidence_id,
            )
        )
    return sorted(found, key=lambda x: (-x.year, aliases[x.account_id]))


def record(ctx: Context, data: CertificateInput) -> CertificateOut:
    with ctx.tx() as db:
        errors = {}
        if db.get(Account, data.account_id) is None:
            errors["account_id"] = "No existe esta cuenta"
        if data.year > today(db).year:
            errors["year"] = "No puede ser un año futuro"
        if data.evidence_id and not all_visible(db, [data.evidence_id]):
            errors["evidence_id"] = "No existe esta evidencia"
        if errors:
            raise invalid(errors)
        row = TaxCertificate(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, recorded_by=ctx.user_id, **dict(data)
        )
        db.add(row)
        db.flush()
        audit.record(db, ctx, "tax_certificate.create", row.id)
        return next(c for c in every(db) if c.id == row.id)
