import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.identity.dependencies import CurrentContext
from app.trading import controls, orders, proposals
from app.trading.schemas import (
    ApproveInput,
    CaptureInput,
    CloseInput,
    ControlInput,
    Fees,
    LimitsInput,
    OrderDetail,
    OrderInput,
    OrderMode,
    OrderPage,
    OrderStatus,
    PositiveAmount,
    PracticeFillInput,
    PreparedProposal,
    Proposal,
    ProposalInput,
    ProposalKind,
    Rules,
    SaleTaxRateInput,
    TermsInput,
    TradingSettings,
)

router = APIRouter()


@router.get("/trading-settings")
def get_settings(ctx: CurrentContext) -> TradingSettings:
    return controls.settings(ctx)


@router.post("/trading-control")
def set_control(ctx: CurrentContext, data: ControlInput) -> TradingSettings:
    return controls.control(ctx, data)


@router.post("/trading-limits")
def set_limits(ctx: CurrentContext, data: LimitsInput) -> TradingSettings:
    return controls.set_limits(ctx, data)


@router.post("/trading-fees")
def set_fees(ctx: CurrentContext, data: Fees) -> TradingSettings:
    return controls.set_fees(ctx, data)


@router.post("/investment-rules")
def set_rules(ctx: CurrentContext, data: Rules) -> TradingSettings:
    return controls.set_rules(ctx, data)


@router.post("/sale-tax-rates")
def set_sale_tax_rate(ctx: CurrentContext, data: SaleTaxRateInput) -> TradingSettings:
    return controls.set_sale_tax_rate(ctx, data)


@router.get("/order-proposal")
def preview_proposal(
    ctx: CurrentContext, account_id: uuid.UUID, kind: ProposalKind, mode: OrderMode,
    amount: PositiveAmount | None = None,
) -> Proposal:
    return proposals.preview(ctx, account_id, kind, mode, amount)


@router.post("/order-proposals", status_code=201)
def prepare_proposal(ctx: CurrentContext, data: ProposalInput) -> PreparedProposal:
    return proposals.prepare(ctx, data)


@router.get("/orders")
def list_orders(
    ctx: CurrentContext,
    mode: OrderMode | None = None,
    status: OrderStatus | None = None,
    account_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> OrderPage:
    return orders.page(ctx, mode, status, account_id, cursor, limit)


@router.post("/orders", status_code=201)
def prepare_order(ctx: CurrentContext, data: OrderInput) -> OrderDetail:
    return orders.prepare(ctx, data)


@router.get("/orders/{id}")
def get_order(ctx: CurrentContext, id: uuid.UUID) -> OrderDetail:
    return orders.get(ctx, id)


@router.post("/orders/{id}/terms")
def change_terms(ctx: CurrentContext, id: uuid.UUID, data: TermsInput) -> OrderDetail:
    return orders.change_terms(ctx, id, data)


@router.post("/orders/{id}/approve")
def approve_order(ctx: CurrentContext, id: uuid.UUID, data: ApproveInput) -> OrderDetail:
    return orders.approve(ctx, id, data)


@router.post("/orders/{id}/capture")
def capture_order(ctx: CurrentContext, id: uuid.UUID, data: CaptureInput) -> OrderDetail:
    return orders.capture(ctx, id, data)


@router.post("/orders/{id}/close")
def close_order(ctx: CurrentContext, id: uuid.UUID, data: CloseInput) -> OrderDetail:
    return orders.close(ctx, id, data)


@router.post("/orders/{id}/practice-fills")
def fill_practice_order(ctx: CurrentContext, id: uuid.UUID, data: PracticeFillInput) -> OrderDetail:
    return orders.practice_fill(ctx, id, data)
