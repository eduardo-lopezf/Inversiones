import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Response

from app.identity.dependencies import CurrentContext
from app.ledger import accounts, drafts, export, queries
from app.ledger.schemas import (
    AccountInput,
    AccountOut,
    ConfirmInput,
    CorrectionInput,
    DraftOut,
    Market,
    TransactionInput,
    TransactionOut,
    TransactionPage,
    TransactionType,
)
from app.reconciliation.status import latest_by_account

router = APIRouter()


@router.get("/accounts")
def list_accounts(ctx: CurrentContext) -> list[AccountOut]:
    with ctx.tx() as db:
        reconciled = latest_by_account(db)
        return [accounts.present(a, reconciled.get(a.id, ("never",))[0]) for a in accounts.every(db)]


@router.post("/accounts", status_code=201)
def create_account(ctx: CurrentContext, data: AccountInput) -> AccountOut:
    return accounts.create(ctx, data)


@router.post("/transaction-drafts", status_code=201)
def create_draft(ctx: CurrentContext, data: TransactionInput) -> DraftOut:
    return drafts.create(ctx, data)


@router.post("/transaction-drafts/{id}/confirm")
def confirm_draft(
    ctx: CurrentContext, id: uuid.UUID, data: Annotated[ConfirmInput | None, Body()] = None
) -> TransactionOut:
    return drafts.confirm(ctx, id, bool(data and data.accept_duplicates))


@router.delete("/transaction-drafts/{id}", status_code=204)
def discard_draft(ctx: CurrentContext, id: uuid.UUID) -> None:
    drafts.discard(ctx, id)


def filters(
    account_id: uuid.UUID | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    instrument_id: uuid.UUID | None = None,
    listing_id: uuid.UUID | None = None,
    market: Market | None = None,
    type: TransactionType | None = None,
    contract_id: uuid.UUID | None = None,
) -> queries.Filters:
    return queries.Filters(account_id, date_from, date_to, instrument_id, listing_id, market, type, contract_id)


CurrentFilters = Annotated[queries.Filters, Depends(filters)]


@router.get("/transactions")
def list_transactions(
    ctx: CurrentContext,
    where: CurrentFilters,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> TransactionPage:
    with ctx.tx() as db:
        rows, next_cursor = queries.page(db, where, cursor, limit)
        return TransactionPage(items=queries.present(db, rows), next_cursor=next_cursor)


@router.get("/transactions/export")
def export_transactions(ctx: CurrentContext, where: CurrentFilters) -> Response:
    with ctx.tx() as db:
        aliases = {a.id: a.alias for a in accounts.every(db)}
        text = export.to_csv(queries.present(db, queries.every(db, where)), aliases)
    headers = {"Content-Disposition": 'attachment; filename="movimientos.csv"'}
    return Response(text, media_type="text/csv", headers=headers)


@router.post("/transactions/{id}/corrections", status_code=201)
def correct_transaction(ctx: CurrentContext, id: uuid.UUID, data: CorrectionInput) -> DraftOut:
    return drafts.create_correction(ctx, id, data)
