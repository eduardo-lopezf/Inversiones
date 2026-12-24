import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Query, Response

from app.fixed_income import calendar, certificates, contracts, interest, rates
from app.fixed_income.schemas import (
    CalendarOut,
    CertificateInput,
    CertificateOut,
    ContractInput,
    ContractOut,
    InterestOut,
    RateInput,
    RateOut,
    ScheduleInput,
    ScheduleOut,
    Status,
    TermsInput,
)
from app.identity.dependencies import CurrentContext
from app.ledger.schemas import ConfirmInput, DraftOut

router = APIRouter()
Start = Annotated[date, Query(alias="from")]
End = Annotated[date, Query(alias="to")]


@router.get("/contracts")
def list_contracts(
    ctx: CurrentContext, as_of: date | None = None, account_id: uuid.UUID | None = None, status: Status | None = None
) -> list[ContractOut]:
    with ctx.tx() as db:
        return contracts.every(db, as_of, account_id, status)


@router.post("/contract-schedule")
def propose_schedule(ctx: CurrentContext, data: ScheduleInput) -> ScheduleOut:
    with ctx.tx() as db:
        return contracts.propose(db, data)


@router.post("/contract-drafts", status_code=201)
def create_contract_draft(ctx: CurrentContext, data: ContractInput) -> DraftOut:
    return contracts.create(ctx, data)


@router.post("/contract-drafts/{id}/confirm")
def confirm_contract_draft(
    ctx: CurrentContext, id: uuid.UUID, data: Annotated[ConfirmInput | None, Body()] = None
) -> ContractOut:
    return contracts.confirm(ctx, id, bool(data and data.accept_duplicates))


@router.post("/contracts/{id}/terms-drafts", status_code=201)
def create_terms_draft(ctx: CurrentContext, id: uuid.UUID, data: TermsInput) -> DraftOut:
    return contracts.change_terms(ctx, id, data)


@router.get("/payment-calendar")
def get_payment_calendar(ctx: CurrentContext, start: Start, end: End) -> CalendarOut:
    with ctx.tx() as db:
        return calendar.payment_calendar(db, start, end)


@router.get("/interest")
def get_interest(ctx: CurrentContext, start: Start, end: End) -> InterestOut:
    with ctx.tx() as db:
        return interest.summary(db, start, end)


@router.get("/interest/export", response_class=Response)
def export_interest(ctx: CurrentContext, start: Start, end: End) -> Response:
    with ctx.tx() as db:
        content = interest.to_csv(db, start, end)
    headers = {"Content-Disposition": 'attachment; filename="intereses.csv"'}
    return Response(content, media_type="text/csv; charset=utf-8", headers=headers)


@router.get("/tax-certificates")
def list_certificates(ctx: CurrentContext) -> list[CertificateOut]:
    with ctx.tx() as db:
        return certificates.every(db)


@router.post("/tax-certificates", status_code=201)
def create_certificate(ctx: CurrentContext, data: CertificateInput) -> CertificateOut:
    return certificates.record(ctx, data)


@router.get("/withholding-rates")
def list_rates(ctx: CurrentContext) -> list[RateOut]:
    with ctx.tx() as db:
        return [RateOut.of(row) for _, row in sorted(rates.current(db).items(), reverse=True)]


@router.post("/withholding-rates", status_code=201)
def create_rate(ctx: CurrentContext, data: RateInput) -> RateOut:
    return RateOut.of(rates.record(ctx, data.year, data.rate, data.source))
