"""Formas de la API de contratos (contracts/api.yaml de 002)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.decimals import Amount, Dec
from app.fixed_income.models import WithholdingRate
from app.fixed_income.schedule import MAX_DATES, Plan, Scheduled, Terms
from app.ledger.schemas import unique_ids

# Los contratos a plazo solo existen en pesos (data-model.md de 002)
CURRENCY = "MXN"
Product = Literal["PRLV", "CEDE"]
Status = Literal["active", "overdue", "finished"]
Basis = Literal[360, 365]
Alias = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Year = Annotated[int, Field(ge=2000, le=2100)]
Last4 = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{4}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TermsModel(Input):
    annual_rate: Dec
    start_date: date
    payment_dates: Annotated[list[date], Field(min_length=1, max_length=MAX_DATES)]
    interest_basis: Basis = 360
    withholding_basis: Basis = 365

    def value(self) -> Terms:
        return Terms(
            self.annual_rate, self.start_date, tuple(self.payment_dates), self.interest_basis, self.withholding_basis
        )

    @classmethod
    def of(cls, terms: Terms) -> Self:
        return cls(
            annual_rate=terms.annual_rate, start_date=terms.start_date, payment_dates=list(terms.payment_dates),
            interest_basis=terms.interest_basis, withholding_basis=terms.withholding_basis,
        )


class ScheduleInput(Input):
    product: Product
    currency: Literal["MXN"]
    principal: Amount
    annual_rate: Dec
    start_date: date
    maturity_date: date
    opening_date: date | None = None
    payment_dates: Annotated[list[date], Field(max_length=MAX_DATES)] | None = None
    interest_basis: Basis = 360
    withholding_basis: Basis = 365


class PaymentInput(Input):
    type: Literal["INTEREST", "REDEMPTION"]
    trade_date: date
    scheduled_date: date | None = None
    principal: Amount | None = None
    interest: Amount | None = None
    withholding: Amount | None = None


class ContractInput(Input):
    account_id: uuid.UUID
    product: Product
    alias: Alias
    last4: Last4 | None = None
    currency: Literal["MXN"]
    principal: Amount
    # Sin fecha de corte se registra la contratación
    opening_date: date | None = None
    terms: TermsModel
    payments: Annotated[list[PaymentInput], Field(max_length=MAX_DATES)]
    evidence_ids: Annotated[list[uuid.UUID], Field(max_length=10), AfterValidator(unique_ids)] | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class TermsInput(Input):
    alias: Alias
    last4: Last4 | None = None
    terms: TermsModel
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class EstimateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    gross: Dec
    withholding: Dec | None
    net: Dec | None
    # Años sin tasa. Uso interno: la respuesta los agrupa en su propio campo missing
    missing: frozenset[int] = Field(default=frozenset(), exclude=True)


class PaidOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    paid_on: date
    principal: Dec
    gross: Dec
    withholding: Dec
    net: Dec
    gross_difference: Dec | None
    withholding_difference: Dec | None


class ScheduledOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scheduled_date: date
    status: str
    is_maturity: bool
    principal: Dec
    estimate: EstimateOut | None
    paid: PaidOut | None


def present_items(items: list[Scheduled]) -> list[ScheduledOut]:
    return [ScheduledOut.model_validate(item) for item in items]


class ScheduleOut(BaseModel):
    currency: str
    missing: list[str]
    items: list[ScheduledOut]

    @classmethod
    def of(cls, currency: str, plan: Plan) -> Self:
        return cls(currency=currency, missing=[str(y) for y in plan.missing], items=present_items(plan.items))


class ContractOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    product: str
    alias: str
    masked_number: str | None
    currency: str
    status: str
    principal: Dec
    initial_principal: Dec
    terms: TermsModel
    maturity_date: date
    history_complete: bool
    # Bruto estimado; no forma parte del total del portafolio
    accrued_interest: Dec
    missing: list[str]
    schedule: list[ScheduledOut]


class CalendarItem(ScheduledOut):
    contract_id: uuid.UUID
    alias: str
    product: str
    account_id: uuid.UUID


class CalendarTotals(BaseModel):
    """Lo que falta cobrar. Nulo significa que falta la tasa de un año, nunca cero."""

    principal: Dec
    gross: Dec
    withholding: Dec | None
    net: Dec | None


class Period(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True)

    date_from: date = Field(serialization_alias="from")
    date_to: date = Field(serialization_alias="to")
    currency: str


class CalendarOut(Period):
    missing: list[str]
    overdue: list[CalendarItem]
    items: list[CalendarItem]
    totals: CalendarTotals


class InterestAmounts(BaseModel):
    gross: Dec
    withholding: Dec
    net: Dec

    @staticmethod
    def of(gross: Decimal, withholding: Decimal) -> InterestAmounts:
        return InterestAmounts(gross=gross, withholding=withholding, net=gross - withholding)


class InterestItem(InterestAmounts):
    contract_id: uuid.UUID
    alias: str
    product: str
    year: int


class InterestYear(InterestAmounts):
    year: int


class InterestOut(Period):
    items: list[InterestItem]
    years: list[InterestYear]
    total: InterestAmounts


def _not_negative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("No puede ser negativo")
    return value


Reported = Annotated[Amount, AfterValidator(_not_negative)]


class CertificateInput(Input):
    account_id: uuid.UUID
    year: Year
    currency: Literal["MXN"]
    nominal_interest: Reported
    withholding: Reported
    evidence_id: uuid.UUID | None = None


class CertificateOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    year: int
    currency: str
    nominal_interest: Dec
    withholding: Dec
    recorded_interest: Dec
    recorded_withholding: Dec
    # Constancia menos registro
    interest_difference: Dec
    withholding_difference: Dec
    history_complete: bool
    evidence_id: uuid.UUID | None


class RateInput(Input):
    year: Year
    rate: Dec
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class RateOut(BaseModel):
    country: str
    year: int
    rate: Dec
    source: str
    shared: bool

    @classmethod
    def of(cls, row: WithholdingRate) -> Self:
        return cls(
            country=row.country, year=row.year, rate=row.rate, source=row.source, shared=row.workspace_id is None
        )
