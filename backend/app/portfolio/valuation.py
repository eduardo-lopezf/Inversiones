"""Valor, ganancia y efecto cambiario de posiciones abiertas. Funciones puras (research.md R6).

None significa que falta un dato; nunca se sustituye por cero.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, localcontext

from app.core.decimals import CONTEXT
from app.ledger.cost import Holding

ZERO = Decimal(0)
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Valuation:
    value: Decimal | None = None
    value_mxn: Decimal | None = None
    gain: Decimal | None = None
    gain_mxn: Decimal | None = None
    asset_effect_mxn: Decimal | None = None
    fx_effect_mxn: Decimal | None = None
    return_pct: Decimal | None = None


@dataclass(frozen=True)
class Totals:
    cost_mxn: Decimal | None
    gain_mxn: Decimal | None
    return_pct: Decimal | None


def percent(part: Decimal | None, whole: Decimal | None) -> Decimal | None:
    if part is None or not whole:
        return None
    with localcontext(CONTEXT):
        return part * HUNDRED / whole


def value_holding(h: Holding, price: Decimal | None, rate: Decimal | None) -> Valuation:
    """rate es MXN por unidad de la moneda del listado: 1 si cotiza en pesos."""
    if h.quantity == 0:
        return Valuation(ZERO, ZERO, ZERO, ZERO, ZERO, ZERO, None)
    if price is None:
        return Valuation()
    with localcontext(CONTEXT):
        value = h.quantity * price
        value_mxn = None if rate is None else value * rate
        gain = None if h.cost is None else value - h.cost
        if rate is None or h.cost is None or h.cost_mxn is None:
            return Valuation(value, value_mxn, gain)
        # Ambos efectos suman exactamente valor − costo en MXN
        asset, fx = gain * rate, h.cost * rate - h.cost_mxn
        return Valuation(value, value_mxn, gain, asset + fx, asset, fx, percent(asset + fx, h.cost_mxn))


def add_up(values: Iterable[Decimal | None]) -> Decimal | None:
    """Una suma con un dato faltante también falta."""
    values = list(values)
    return None if None in values else sum(values, ZERO)


def total(items: Iterable[tuple[Holding, Valuation]]) -> Totals:
    items = list(items)
    cost = add_up(h.cost_mxn for h, _ in items)
    gain = add_up(v.gain_mxn for _, v in items)
    return Totals(cost, gain, percent(gain, cost))
