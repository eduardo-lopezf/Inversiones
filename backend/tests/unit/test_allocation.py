"""Caso de quickstart.md de 003, calculado a mano, y propiedades de las propuestas."""

import uuid
from dataclasses import replace
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.trading.allocation import Asset, Bounds, contribute, rebalance

A = Asset(uuid.UUID(int=1), "AAA", D(60), D(50000), D(500), D(100))
B = Asset(uuid.UUID(int=2), "BBB", D(40), D(50000), D(250), D(200))
BOUNDS = Bounds(D("0.0025"), D("0.16"), None, D(10000), D(15000))


def summary(trades):
    return [(t.asset.name, t.side, t.quantity, t.cost.total) for t in trades]


def test_the_contribution_of_the_reference_case():
    plan = contribute([A, B], D(10000), BOUNDS)
    assert summary(plan.trades) == [("AAA", "BUY", 19, D("9527.55"))]
    assert plan.gaps == {A.instrument_id: D(16000), B.instrument_id: D(-6000)}
    assert plan.leftover == D("472.45") and plan.next_buys == [] and plan.notes == []


def test_the_month_limit_reduces_it_and_says_so():
    plan = contribute([A, B], D(10000), replace(BOUNDS, month_left_mxn=D(5500)))
    assert summary(plan.trades) == [("AAA", "BUY", 11, D("5515.95"))]
    assert plan.leftover == D("4484.05")
    assert len(plan.notes) == 1 and "mensual" in plan.notes[0]


def test_less_cash():
    plan = contribute([A, B], D("5014.50"), BOUNDS)
    assert summary(plan.trades) == [("AAA", "BUY", 10, D("5014.50"))] and plan.leftover == 0


def test_the_order_limit_reduces_it_and_says_so():
    plan = contribute([A, B], D(10000), replace(BOUNDS, max_order_mxn=D(4999)))
    assert summary(plan.trades)[0][2] == 9 and "por orden" in plan.notes[0]


def test_the_rebalance_of_the_reference_case():
    plan = rebalance([A, B], D(5), BOUNDS)
    assert summary(plan.trades) == [("BBB", "SELL", 40, D("9971.00"))]
    assert summary(plan.next_buys) == [("AAA", "BUY", 19, D("9527.55"))]
    assert plan.leftover == D("443.45")


@pytest.mark.parametrize(("tolerance", "sells"), [(D("9.99"), 1), (D(10), 0), (D(11), 0)])
def test_it_only_sells_beyond_the_tolerance(tolerance, sells):
    plan = rebalance([A, B], tolerance, BOUNDS)
    assert len(plan.trades) == sells
    if not sells:
        assert "tolerancia" in plan.notes[0] and plan.next_buys == [] and plan.leftover == 0


def test_it_sells_only_what_is_free_in_that_listing():
    plan = rebalance([A, replace(B, free=D("7.9"))], D(5), BOUNDS)
    assert plan.trades[0].quantity == 7 and "disponibles" in plan.notes[0]


def test_what_is_not_allowed_is_left_out_and_explained():
    plan = contribute([replace(A, allowed=False), B], D(10000), BOUNDS)
    assert plan.trades == [] and plan.leftover == 10000 and "permitidos" in plan.notes[0]


def test_not_enough_for_a_single_share():
    plan = contribute([A, B], D("501.44"), BOUNDS)
    assert plan.trades == [] and plan.leftover == D("501.44") and "un título completo" in plan.notes[-1]
    assert contribute([A, B], D("501.45"), BOUNDS).trades[0].quantity == 1


def test_an_empty_account_starts_from_its_target():
    empty = [replace(A, value=D(0), free=D(0)), replace(B, value=D(0), free=D(0))]
    plan = contribute(empty, D(10000), BOUNDS)
    assert summary(plan.trades) == [("AAA", "BUY", 12, D("6017.40")), ("BBB", "BUY", 15, D("3760.88"))]
    assert rebalance(empty, D(5), BOUNDS).trades == []


def test_dollars_consume_the_limits_in_pesos():
    dollars = Bounds(D(0), D(0), D(18), D(10000), D(15000))
    asset = Asset(uuid.UUID(int=1), "USD", D(100), D(0), D(50), D(0))
    assert contribute([asset], D(5000), dollars).trades[0].quantity == 11


money = st.integers(1, 5_000_000).map(lambda n: D(n) / 100)
prices = st.integers(1, 10_000_000).map(lambda n: D(n) / 10_000)
rates = st.integers(0, 500).map(lambda n: D(n) / 10_000)


@st.composite
def cases(draw):
    count = draw(st.integers(1, 5))
    cuts = sorted(draw(st.lists(st.integers(1, 99), min_size=count - 1, max_size=count - 1, unique=True)))
    weights = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
    assets = []
    for n, weight in enumerate(weights):
        price, held = draw(prices), draw(st.integers(0, 2000))
        free = min(held, draw(st.integers(0, 2000)))
        assets.append(Asset(uuid.UUID(int=n + 1), f"E{n}", D(weight), held * price, price, D(free),
                            draw(st.booleans())))
    limits = [draw(st.none() | money) for _ in range(2)]
    bounds = Bounds(draw(rates), draw(rates), draw(st.none() | st.just(D("17.1234"))), *limits)
    return assets, draw(money), bounds, draw(st.randoms(use_true_random=False))


def check_limits(trades, bounds):
    for t in trades:
        assert t.quantity > 0 and t.quantity == t.quantity.to_integral_value() and t.asset.allowed
        assert bounds.max_order_mxn is None or t.cost.gross_mxn <= bounds.max_order_mxn
    assert bounds.month_left_mxn is None or sum(t.cost.gross_mxn for t in trades) <= bounds.month_left_mxn


@given(cases())
def test_a_contribution_never_exceeds_anything(case):
    assets, amount, bounds, random = case
    plan = contribute(assets, amount, bounds)
    check_limits(plan.trades, bounds)
    assert sum(t.cost.total for t in plan.trades) + plan.leftover == amount and plan.leftover >= 0
    total = sum(a.value for a in assets) + amount
    for t in plan.trades:
        assert t.side == "BUY" and t.asset.value + t.quantity * t.asset.price <= t.asset.target * total / 100
    shuffled = random.sample(assets, len(assets))
    assert contribute(shuffled, amount, bounds) == plan


@given(cases())
def test_a_rebalance_never_exceeds_anything(case):
    assets, _, bounds, random = case
    plan = rebalance(assets, D(5), bounds)
    check_limits(plan.trades, bounds)
    total = sum(a.value for a in assets)
    for t in plan.trades:
        assert t.side == "SELL" and t.quantity <= t.asset.free
        assert t.asset.value - t.quantity * t.asset.price >= t.asset.target * total / 100
    proceeds = sum(t.cost.total for t in plan.trades)
    assert sum(t.cost.total for t in plan.next_buys) + plan.leftover == proceeds and plan.leftover >= 0
    assert all(t.side == "BUY" for t in plan.next_buys)
    shuffled = random.sample(assets, len(assets))
    assert rebalance(shuffled, D(5), bounds) == plan
