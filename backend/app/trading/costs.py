"""Costo, apartado y consumo de límite de una orden. Funciones puras (data-model.md, sección Cálculo)."""

from dataclasses import dataclass
from decimal import Decimal

from app.core.decimals import CONTEXT, to_cents

ZERO = Decimal(0)
ONE = Decimal(1)


@dataclass(frozen=True)
class Cost:
    gross: Decimal
    commission: Decimal
    vat: Decimal
    # Lo que sale en una compra o entra en una venta
    total: Decimal
    gross_mxn: Decimal


def _cents(*factors: Decimal) -> Decimal:
    product = ONE
    for factor in factors:
        product = CONTEXT.multiply(product, factor)
    return to_cents(product)


def in_mxn(amount: Decimal, fx_to_base: Decimal | None) -> Decimal:
    """Sin tipo de cambio, el importe ya está en pesos."""
    return _cents(amount, fx_to_base or ONE)


def cost(
    side: str, quantity: Decimal, price: Decimal, commission_rate: Decimal, vat_rate: Decimal,
    fx_to_base: Decimal | None = None,
) -> Cost:
    gross = _cents(quantity, price)
    commission = _cents(gross, commission_rate)
    vat = _cents(commission, vat_rate)
    charges = commission + vat
    total = gross + charges if side == "BUY" else gross - charges
    return Cost(gross, commission, vat, total, in_mxn(gross, fx_to_base))


@dataclass(frozen=True)
class Reserve:
    cash: Decimal = ZERO
    quantity: Decimal = ZERO


def reserve(side: str, pending: Decimal, price: Decimal, commission_rate: Decimal, vat_rate: Decimal) -> Reserve:
    """Una compra aparta efectivo; una venta, títulos."""
    if side == "SELL":
        return Reserve(quantity=pending)
    return Reserve(cash=cost(side, pending, price, commission_rate, vat_rate).total)
