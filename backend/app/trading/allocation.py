"""Aportación y rebalanceo hacia la distribución objetivo. Funciones puras y deterministas (003, research.md R8)."""

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from decimal import ROUND_FLOOR, Decimal

from app.core.decimals import CONTEXT
from app.trading.costs import ZERO, Cost, cost

HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Asset:
    """Un ETF de las reglas. Todo está en la moneda de las reglas, que es la del listado donde se opera."""

    instrument_id: uuid.UUID
    name: str
    # Porcentaje objetivo
    target: Decimal
    # De todos sus listados en la cuenta
    value: Decimal
    price: Decimal
    # Títulos que se pueden vender en el listado donde se opera
    free: Decimal
    allowed: bool = True


@dataclass(frozen=True)
class Bounds:
    commission_rate: Decimal
    vat_rate: Decimal
    fx_to_base: Decimal | None
    # Nulo: sin límite, solo en práctica
    max_order_mxn: Decimal | None
    month_left_mxn: Decimal | None


@dataclass(frozen=True)
class Trade:
    asset: Asset
    side: str
    quantity: Decimal
    cost: Cost


@dataclass
class Plan:
    # Por ETF, positivo es faltante
    gaps: dict[uuid.UUID, Decimal]
    trades: list[Trade] = field(default_factory=list)
    next_buys: list[Trade] = field(default_factory=list)
    leftover: Decimal = ZERO
    notes: list[str] = field(default_factory=list)


def _whole(value: Decimal) -> int:
    return max(0, int(value.to_integral_value(ROUND_FLOOR)))


def _most(top: int, fits: Callable[[int], bool]) -> int:
    """La mayor cantidad que cabe. El costo nunca baja al agregar títulos, así que basta buscar por mitades."""
    low = 0
    while low < top:
        middle = (low + top + 1) // 2
        if fits(middle):
            low = middle
        else:
            top = middle - 1
    return low


def _gaps(assets: Iterable[Asset], total: Decimal) -> dict[uuid.UUID, Decimal]:
    return {a.instrument_id: CONTEXT.divide(a.target * total, HUNDRED) - a.value for a in assets}


def _by_size(assets: Iterable[Asset], size: dict[uuid.UUID, Decimal], sign: int) -> list[Asset]:
    """De mayor a menor. El identificador desempata, para que el orden de los datos no cambie el resultado."""
    return sorted((a for a in assets if size[a.instrument_id] * sign > 0),
                  key=lambda a: (-size[a.instrument_id] * sign, a.instrument_id))


class _Limits:
    """Aplica los límites en MXN a una orden tras otra y explica lo que recortó."""

    def __init__(self, bounds: Bounds, notes: list[str]):
        self.bounds, self.month_left, self.notes = bounds, bounds.month_left_mxn, notes

    def cost(self, asset: Asset, side: str, quantity: int) -> Cost:
        b = self.bounds
        return cost(side, Decimal(quantity), asset.price, b.commission_rate, b.vat_rate, b.fx_to_base)

    def trade(self, asset: Asset, side: str, top: int) -> Trade | None:
        if not top:
            return None
        if not asset.allowed:
            self.notes.append(f"{asset.name} no está entre tus ETF permitidos.")
            return None
        for limit, name in ((self.bounds.max_order_mxn, "por orden"), (self.month_left, "mensual")):
            if limit is None:
                continue
            fits = _most(top, lambda q, limit=limit: self.cost(asset, side, q).gross_mxn <= limit)
            if fits < top:
                self.notes.append(f"Tu máximo {name} redujo {asset.name} de {top} a {fits} títulos.")
                top = fits
        if not top:
            return None
        found = Trade(asset, side, Decimal(top), self.cost(asset, side, top))
        if self.month_left is not None:
            self.month_left -= found.cost.gross_mxn
        return found


def _buy(assets: Iterable[Asset], gaps: dict[uuid.UUID, Decimal], money: Decimal,
         limits: _Limits) -> tuple[list[Trade], Decimal]:
    trades = []
    for asset in _by_size(assets, gaps, 1):
        wanted = _whole(CONTEXT.divide(gaps[asset.instrument_id], asset.price))
        # Dividir puede redondear hacia arriba
        if wanted * asset.price > gaps[asset.instrument_id]:
            wanted -= 1
        payable = _most(wanted, lambda q, a=asset, left=money: limits.cost(a, "BUY", q).total <= left)
        if found := limits.trade(asset, "BUY", payable):
            trades.append(found)
            money -= found.cost.total
    return trades, money


def contribute(assets: Iterable[Asset], amount: Decimal, bounds: Bounds) -> Plan:
    assets = list(assets)
    plan = Plan(_gaps(assets, sum((a.value for a in assets), ZERO) + amount))
    plan.trades, plan.leftover = _buy(assets, plan.gaps, amount, _Limits(bounds, plan.notes))
    if not plan.trades and not plan.notes:
        plan.notes.append("La aportación no alcanza para un título completo sin rebasar tu objetivo.")
    return plan


def rebalance(assets: Iterable[Asset], tolerance: Decimal, bounds: Bounds) -> Plan:
    """Prepara solo las ventas: su dinero no está disponible hasta que liquidan. Las compras son previstas."""
    assets = list(assets)
    total = sum((a.value for a in assets), ZERO)
    plan = Plan(_gaps(assets, total))
    if all(abs(gap) * HUNDRED <= tolerance * total for gap in plan.gaps.values()):
        plan.notes.append(f"Ningún ETF se desvía más que tu tolerancia de {tolerance.normalize():f} puntos.")
        return plan

    limits, after = _Limits(bounds, plan.notes), {a.instrument_id: a for a in assets}
    for asset in _by_size(assets, plan.gaps, -1):
        excess = -plan.gaps[asset.instrument_id]
        wanted = _whole(CONTEXT.divide(excess, asset.price))
        if wanted * asset.price > excess:
            wanted -= 1
        available = min(wanted, _whole(asset.free))
        if available < wanted:
            plan.notes.append(
                f"Solo hay {available} títulos disponibles de {asset.name} donde lo operas; sobran {wanted}."
            )
        if found := limits.trade(asset, "SELL", available):
            plan.trades.append(found)
            after[asset.instrument_id] = replace(asset, value=asset.value - found.quantity * asset.price)
    if not plan.trades:
        if not plan.notes:
            plan.notes.append("El excedente no alcanza para vender un título completo.")
        return plan

    proceeds = sum((t.cost.total for t in plan.trades), ZERO)
    later = list(after.values())
    # Otro mes u otro momento: lo que quede del límite mensual se sabrá cuando haya efectivo
    next_limits = _Limits(replace(bounds, month_left_mxn=None), [])
    gaps = _gaps(later, sum((a.value for a in later), ZERO) + proceeds)
    plan.next_buys, plan.leftover = _buy(later, gaps, proceeds, next_limits)
    return plan
