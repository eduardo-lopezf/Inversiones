"""Forma pública de la configuración y las órdenes (contracts/api.yaml de 003)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.decimals import Amount, Dec
from app.identity.second_factor import Code
from app.ledger.schemas import Currency, Market

Side = Literal["BUY", "SELL"]
OrderMode = Literal["real", "practice"]
OrderStatus = Literal["prepared", "approved", "captured", "partial", "filled", "cancelled", "rejected", "expired"]
Outcome = Literal["cancelled", "rejected", "expired"]
ProposalKind = Literal["CONTRIBUTION", "REBALANCE"]


def _positive(value: Decimal) -> Decimal:
    if value <= 0:
        raise ValueError("Debe ser mayor que 0")
    return value


def _whole(value: Decimal) -> Decimal:
    if value != value.to_integral_value():
        raise ValueError("Debe ser un número entero de títulos")
    return value


def _price(value: Decimal) -> Decimal:
    if value != round(value, 4):
        raise ValueError("Admite como máximo 4 decimales")
    return value


def _fraction(top: str):
    def check(value: Decimal) -> Decimal:
        if not 0 <= value <= Decimal(top):
            raise ValueError(f"Debe estar entre 0 y {top}")
        return value

    return AfterValidator(check)


def _distinct(values: list) -> list:
    if len(set(values)) < len(values):
        raise ValueError("Hay un valor repetido")
    return values


PositiveAmount = Annotated[Amount, AfterValidator(_positive)]
Quantity = Annotated[Dec, AfterValidator(_positive), AfterValidator(_whole)]
Price = Annotated[Dec, AfterValidator(_positive), AfterValidator(_price)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RequestId = Annotated[str, StringConstraints(min_length=8, max_length=80)]
Rationale = Annotated[str, StringConstraints(max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Configuración


class ControlInput(Input):
    kind: Literal["PAUSE", "RESUME", "ENABLE_REAL", "PRACTICE_RESET"]
    code: Code | None = None


class Limits(Input):
    max_order_mxn: PositiveAmount
    max_month_mxn: PositiveAmount
    max_price_age_days: Annotated[int, Field(ge=0, le=7, strict=True)]
    listing_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200), AfterValidator(_distinct)]


class LimitsInput(Limits):
    code: Code | None = None


class Fees(Input):
    account_id: uuid.UUID
    commission_rate: Annotated[Dec, _fraction("0.05")]
    vat_rate: Annotated[Dec, _fraction("1")]


class SaleTaxRateInput(Input):
    listing_id: uuid.UUID
    rate: Annotated[Dec, _fraction("1")]
    valid_from: date
    source: Text


class SaleTaxRateOut(SaleTaxRateInput):
    country: str


class Target(Input):
    listing_id: uuid.UUID
    weight: Annotated[Dec, AfterValidator(_positive)]


class Rules(Input):
    account_id: uuid.UUID
    currency: Currency
    tolerance: Annotated[Dec, AfterValidator(_positive), _fraction("50")]
    allow_sells: Annotated[bool, Field(strict=True)]
    contribution_amount: PositiveAmount | None
    contribution_days: Annotated[
        list[Annotated[int, Field(ge=1, le=28, strict=True)]], Field(max_length=4), AfterValidator(_distinct)
    ]
    targets: Annotated[list[Target], Field(min_length=1, max_length=100)]


class Practice(BaseModel):
    buy_done: bool
    sell_done: bool


class LimitUsage(BaseModel):
    mode: OrderMode
    used_month_mxn: Dec
    left_month_mxn: Dec | None


class ContributionDue(BaseModel):
    account_id: uuid.UUID
    due_date: date
    amount: Dec
    currency: Currency


class TradingSettings(BaseModel):
    paused: bool
    real_enabled: bool
    practice: Practice
    limits: Limits | None
    usage: list[LimitUsage]
    fees: list[Fees]
    rules: list[Rules]
    sale_tax_rates: list[SaleTaxRateOut]
    contributions_due: list[ContributionDue]


# Órdenes


class TermsInput(Input):
    account_id: uuid.UUID
    listing_id: uuid.UUID
    side: Side
    quantity: Quantity
    limit_price: Price
    valid_until: date | None = None


class OrderInput(TermsInput):
    request_id: RequestId
    mode: OrderMode
    rationale: Rationale | None = None


class ApproveInput(Input):
    terms_id: uuid.UUID
    code: Code


class CaptureInput(Input):
    terms_id: uuid.UUID


class CloseInput(Input):
    outcome: Outcome


class PracticeFillInput(Input):
    quantity: Quantity
    price: Price


class Issue(BaseModel):
    code: str
    message: str
    blocking: bool


class OrderCost(BaseModel):
    currency: Currency
    gross: Dec
    commission: Dec
    vat: Dec
    total: Dec
    gross_mxn: Dec
    fx_to_base: Dec | None
    fx_date: date | None
    fx_source: str | None


class SaleEstimate(BaseModel):
    currency: Currency
    gain: Dec | None
    tax: Dec | None
    tax_rate: Dec | None
    tax_country: str | None
    tax_source: str | None
    tax_valid_from: date | None


class Available(BaseModel):
    cash: Dec
    quantity: Dec


class HistoryItem(BaseModel):
    kind: Literal["PREPARED", "TERMS", "APPROVED", "CAPTURED", "CLOSED"]
    at: datetime
    terms_id: uuid.UUID | None


class OrderOut(BaseModel):
    id: uuid.UUID
    terms_id: uuid.UUID
    mode: OrderMode
    status: OrderStatus
    needs_confirmation: bool
    account_id: uuid.UUID
    listing_id: uuid.UUID
    ticker: str
    market: Market
    side: Side
    quantity: Dec
    limit_price: Dec
    currency: Currency
    valid_until: date
    cost: OrderCost
    sale_estimate: SaleEstimate | None
    reserved_cash: Dec
    reserved_quantity: Dec
    available_after: Available
    filled_quantity: Dec
    pending_quantity: Dec
    transaction_ids: list[uuid.UUID]
    deviations: list[str]
    issues: list[Issue]
    can_capture: bool
    approved_at: datetime | None
    prepared_by: Literal["user", "api_token"]
    prepared_at: datetime
    proposal_id: uuid.UUID | None
    proposal_kind: ProposalKind | None
    passed_checks: list[str]
    rationale: str | None


class OrderDetail(OrderOut):
    history: list[HistoryItem]


class OrderPage(BaseModel):
    items: list[OrderOut]
    next_cursor: str | None


# Propuestas


class ProposalInput(Input):
    request_id: RequestId
    account_id: uuid.UUID
    kind: ProposalKind
    mode: OrderMode
    amount: PositiveAmount | None = None
    rationale: Rationale | None = None


class ProposalPrice(BaseModel):
    listing_id: uuid.UUID
    value: Dec
    currency: Currency
    date: date
    source: str


class ProposalRate(BaseModel):
    rate: Dec
    date: date
    source: str


class Allocation(BaseModel):
    instrument_id: uuid.UUID
    name: str
    value: Dec
    weight: Dec | None
    target: Dec
    gap: Dec


class ProposedOrder(BaseModel):
    listing_id: uuid.UUID
    ticker: str
    market: Market
    side: Side
    quantity: Dec
    limit_price: Dec
    cost: OrderCost
    sale_estimate: SaleEstimate | None


class Proposal(BaseModel):
    kind: ProposalKind
    mode: OrderMode
    account_id: uuid.UUID
    currency: Currency
    as_of: date
    amount: Dec | None
    prices: list[ProposalPrice]
    fx: ProposalRate | None
    allocation: list[Allocation]
    orders: list[ProposedOrder]
    next_buys: list[ProposedOrder]
    leftover: Dec
    notes: list[str]


class PreparedProposal(BaseModel):
    proposal: Proposal
    orders: list[OrderOut]
