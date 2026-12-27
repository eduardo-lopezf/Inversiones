"""Convierte una captura en partidas con signo. Funciones puras; tablas de tipos en el data-model.md de 001 y 002."""

import dataclasses
from dataclasses import dataclass
from decimal import Decimal

from app.core.decimals import CONTEXT, to_cents
from app.core.errors import invalid
from app.ledger.entries import Entry, Leg
from app.ledger.schemas import TransactionInput

REQUIRED = "Dato obligatorio"
NOT_APPLICABLE = "No aplica para este movimiento"
POSITIVE = "Debe ser mayor que 0"
FX_FIELDS = ("fx_to_base", "fx_date", "fx_source")
COMMON = {"account_id", "type", "trade_date", "evidence_ids", "note"}


@dataclass(frozen=True)
class Rule:
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()


TRADE = ("listing_id", "quantity", "unit_price")
RULES = {
    "OPENING": Rule((), ("listing_id", "quantity", "opening_cost", "currency", "amount", *FX_FIELDS)),
    "BUY": Rule(TRADE, ("order_id", "settlement_date", "currency", "fee", "vat", *FX_FIELDS)),
    "SELL": Rule(TRADE, ("order_id", "settlement_date", "currency", "fee", "vat", "withholding", *FX_FIELDS)),
    "DIVIDEND": Rule(("listing_id", "currency", "amount"), ("settlement_date", "withholding")),
    "FEE": Rule(("currency", "amount"), ("vat",)),
    "TAX": Rule(("currency", "amount")),
    "DEPOSIT": Rule(("currency", "amount"), ("settlement_date",)),
    "WITHDRAWAL": Rule(("currency", "amount"), ("settlement_date",)),
    "FX_CONVERSION": Rule(("currency", "amount", "to_currency", "to_amount"), ("settlement_date", "fee")),
    "SPLIT": Rule(("listing_id", "split_from", "split_to")),
    "PLACEMENT": Rule(("contract_id", "principal")),
    "INTEREST": Rule(("contract_id", "interest"), ("withholding", "scheduled_date")),
    "REDEMPTION": Rule(("contract_id", "principal"), ("interest", "withholding", "scheduled_date")),
}
CONTRACT_OPENING = Rule(("contract_id", "principal"))
STRICTLY_POSITIVE = (
    "quantity", "unit_price", "amount", "to_amount", "split_from", "split_to", "fx_to_base", "principal", "interest",
)
NOT_NEGATIVE = ("fee", "vat", "withholding", "opening_cost")


def _errors(data: TransactionInput, listing_currency: str | None) -> dict[str, str]:
    contract_opening = data.type == "OPENING" and data.contract_id is not None
    rule = CONTRACT_OPENING if contract_opening else RULES[data.type]
    given = {name for name in TransactionInput.model_fields if getattr(data, name) is not None} - COMMON
    required = set(rule.required)
    allowed = required | set(rule.optional)

    if data.type == "OPENING" and not contract_opening:
        cash, security = {"currency", "amount"}, {"quantity", "opening_cost"}
        if data.listing_id is None and not given & cash:
            required.add("listing_id")
        if data.listing_id is not None:
            required.add("quantity")
        else:
            allowed -= security
        if given & cash:
            required |= cash

    needs_rate = listing_currency == "USD" and (
        data.type in ("BUY", "SELL") or (data.type == "OPENING" and data.opening_cost is not None)
    )
    if needs_rate:
        required |= set(FX_FIELDS)
    else:
        allowed -= set(FX_FIELDS)

    errors = {name: REQUIRED for name in required - given} | {name: NOT_APPLICABLE for name in given - allowed}
    for names, is_wrong, message in (
        (STRICTLY_POSITIVE, lambda v: v <= 0, POSITIVE),
        (NOT_NEGATIVE, lambda v: v < 0, "No puede ser negativo"),
    ):
        for name in names:
            value = getattr(data, name)
            if value is not None and is_wrong(value):
                errors.setdefault(name, message)

    if data.settlement_date and data.settlement_date < data.trade_date:
        errors.setdefault("settlement_date", "No puede ser anterior a la operación")
    if data.type in ("BUY", "SELL") and data.currency and listing_currency and data.currency != listing_currency:
        errors.setdefault("currency", f"Este listado cotiza en {listing_currency}")
    if data.to_currency and data.to_currency == data.currency:
        errors.setdefault("to_currency", "Debe ser distinta de la moneda de origen")
    if data.split_from and data.split_from == data.split_to:
        errors.setdefault("split_to", "Debe ser distinto del valor inicial")
    if data.contract_id and data.withholding and data.withholding > (data.interest or 0) + (data.principal or 0):
        errors.setdefault("withholding", "No puede superar lo que pagó el contrato")
    return errors


def build_entry(data: TransactionInput, listing_currency: str | None) -> Entry:
    """La moneda es la del listado o la del contrato, si el movimiento tiene uno."""
    if errors := _errors(data, listing_currency):
        raise invalid(errors)

    def security(category, quantity, cost=None):
        return Leg("SECURITY", category, listing_id=data.listing_id, quantity=quantity, cost_amount=cost)

    def cash(category, amount, currency=data.currency or listing_currency):
        return Leg("CASH", category, currency=currency, amount=amount)

    def contract(category, amount):
        return Leg("CONTRACT", category, currency=listing_currency, amount=amount)

    def charges(*names):
        return [cash(name, -value) for name in names if (value := getattr(data, name))]

    legs: list[Leg]
    match data.type:
        case "OPENING" if data.contract_id:
            legs = [contract("opening", data.principal)]
        case "PLACEMENT":
            legs = [contract("principal", data.principal), cash("principal", -data.principal)]
        case "INTEREST":
            legs = [cash("income", data.interest), *charges("withholding")]
        case "REDEMPTION":
            legs = [contract("principal", -data.principal), cash("principal", data.principal)]
            legs += [cash("income", data.interest)] if data.interest else []
            legs += charges("withholding")
        case "OPENING":
            legs = [security("opening", data.quantity, data.opening_cost)] if data.listing_id else []
            if data.amount is not None:
                legs.append(cash("opening", data.amount))
        case "BUY" | "SELL":
            sign = 1 if data.type == "BUY" else -1
            # El efectivo se mueve en centavos, aunque el precio tenga más decimales
            gross = to_cents(CONTEXT.multiply(data.quantity, data.unit_price))
            legs = [security("principal", sign * data.quantity), cash("principal", -sign * gross)]
            legs += charges("fee", "vat", "withholding")
        case "DIVIDEND":
            legs = [security("income", Decimal(0)), cash("income", data.amount)]
            legs += charges("withholding")
        case "FEE":
            legs = [cash("fee", -data.amount), *charges("vat")]
        case "TAX":
            legs = [cash("withholding", -data.amount)]
        case "DEPOSIT":
            legs = [cash("transfer", data.amount)]
        case "WITHDRAWAL":
            legs = [cash("transfer", -data.amount)]
        case "FX_CONVERSION":
            legs = [cash("conversion", -data.amount), cash("conversion", data.to_amount, data.to_currency)]
            legs += charges("fee")
        case "SPLIT":
            legs = [security("split", Decimal(0))]

    return Entry(
        account_id=data.account_id, type=data.type, trade_date=data.trade_date,
        settlement_date=data.settlement_date or data.trade_date, legs=tuple(legs),
        fx_to_base=data.fx_to_base, fx_date=data.fx_date, fx_source=data.fx_source,
        split_from=data.split_from, split_to=data.split_to, note=data.note, contract_id=data.contract_id,
        scheduled_date=data.scheduled_date, order_id=data.order_id,
    )


def reversal_of(original: Entry, note: str | None = None) -> Entry:
    def negate(value):
        return None if value is None else -value

    legs = tuple(
        dataclasses.replace(
            leg, quantity=negate(leg.quantity), amount=negate(leg.amount), cost_amount=negate(leg.cost_amount)
        )
        for leg in original.legs
    )
    return Entry(
        account_id=original.account_id, type="REVERSAL", trade_date=original.trade_date,
        settlement_date=original.settlement_date, legs=legs, reverses_id=original.id, note=note,
        contract_id=original.contract_id, scheduled_date=original.scheduled_date, order_id=original.order_id,
    )
