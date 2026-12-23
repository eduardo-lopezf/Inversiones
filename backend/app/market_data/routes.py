from fastapi import APIRouter

from app.identity.dependencies import CurrentContext
from app.identity.workspace import today
from app.market_data import service
from app.market_data.schemas import ListingQuote, PriceInput, Quote, RateInput, RefreshOut

router = APIRouter()


@router.get("/prices")
def prices(ctx: CurrentContext) -> list[ListingQuote]:
    with ctx.tx() as db:
        found = service.latest_prices(db, today(db))
    return [ListingQuote(listing_id=listing_id, **quote.model_dump()) for listing_id, quote in found.items()]


@router.post("/prices", status_code=201)
def add_price(ctx: CurrentContext, data: PriceInput) -> ListingQuote:
    return service.add_price(ctx, data)


@router.get("/fx-rates")
def rate(ctx: CurrentContext) -> Quote | None:
    with ctx.tx() as db:
        return service.latest_rate(db, today(db))


@router.post("/fx-rates", status_code=201)
def add_rate(ctx: CurrentContext, data: RateInput) -> Quote:
    return service.add_rate(ctx, data)


@router.post("/fx-rates/refresh")
def refresh(ctx: CurrentContext) -> RefreshOut:
    return service.refresh_rates(ctx)
