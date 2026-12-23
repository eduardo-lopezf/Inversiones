import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.identity.dependencies import CurrentContext
from app.ledger.schemas import Market
from app.portfolio import service
from app.portfolio.income import income
from app.portfolio.schemas import IncomeOut, PortfolioOut

router = APIRouter()


@router.get("/portfolio")
def get_portfolio(
    ctx: CurrentContext, as_of: date | None = None, account_id: uuid.UUID | None = None, market: Market | None = None
) -> PortfolioOut:
    with ctx.tx() as db:
        return service.portfolio(db, as_of, account_id, market)


@router.get("/income")
def get_income(
    ctx: CurrentContext, start: Annotated[date, Query(alias="from")], end: Annotated[date, Query(alias="to")]
) -> IncomeOut:
    with ctx.tx() as db:
        return income(db, start, end)
