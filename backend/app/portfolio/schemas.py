import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.core.decimals import Dec
from app.market_data.schemas import Quote


class PositionOut(BaseModel):
    """Un importe nulo significa que falta un dato, nunca cero."""

    account_id: uuid.UUID
    instrument_id: uuid.UUID
    listing_id: uuid.UUID
    name: str
    market: str
    ticker: str
    currency: str
    quantity: Dec
    cost: Dec | None
    cost_mxn: Dec | None
    value: Dec | None
    value_mxn: Dec | None
    realized_gain: Dec | None
    realized_gain_mxn: Dec | None
    realized_asset_effect_mxn: Dec | None
    realized_fx_effect_mxn: Dec | None
    unrealized_gain: Dec | None
    unrealized_gain_mxn: Dec | None
    unrealized_return_pct: Dec | None
    asset_effect_mxn: Dec | None
    fx_effect_mxn: Dec | None
    price: Quote | None
    # Nulo si cotiza en pesos o si falta el tipo de cambio
    fx: Quote | None


class CashOut(BaseModel):
    account_id: uuid.UUID
    currency: str
    total: Dec
    available: Dec
    value_mxn: Dec | None


class ContractValue(BaseModel):
    contract_id: uuid.UUID
    account_id: uuid.UUID
    product: str
    alias: str
    status: str
    currency: str
    principal: Dec
    value_mxn: Dec
    # Bruto estimado; no forma parte del total
    accrued_interest: Dec
    maturity_date: date


class AccountStatus(BaseModel):
    account_id: uuid.UUID
    alias: str
    status: str
    as_of: date | None


class ExposureListing(BaseModel):
    listing_id: uuid.UUID
    market: str
    ticker: str
    value_mxn: Dec | None


class ExposureOut(BaseModel):
    instrument_id: uuid.UUID
    name: str
    value_mxn: Dec | None
    # Porcentaje del total; ausente si el total está incompleto
    share_pct: Dec | None
    listings: list[ExposureListing]


class PortfolioOut(BaseModel):
    as_of: date
    base_currency: str
    complete: bool
    missing: list[str]
    total_mxn: Dec
    # Las tres partes del total
    securities_mxn: Dec
    fixed_income_mxn: Dec
    cash_mxn: Dec
    includes_cash: bool
    cost_mxn: Dec | None
    unrealized_gain_mxn: Dec | None
    unrealized_return_pct: Dec | None
    fx: Quote | None
    positions: list[PositionOut]
    cash: list[CashOut]
    contracts: list[ContractValue]
    exposure: list[ExposureOut]
    reconciliation: list[AccountStatus]


class IncomeTotal(BaseModel):
    currency: str
    gross: Dec
    withholding: Dec
    net: Dec


class IncomeItem(IncomeTotal):
    instrument_id: uuid.UUID
    listing_id: uuid.UUID
    name: str
    market: str
    ticker: str


class IncomeOut(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True)

    date_from: date = Field(serialization_alias="from")
    date_to: date = Field(serialization_alias="to")
    items: list[IncomeItem]
    totals: list[IncomeTotal]
