"""Cifras de quickstart.md: valor, ganancias, efecto cambiario y totales."""

from decimal import Decimal as D

import pytest

from app.core.decimals import round_display
from app.ledger.cost import Holding, replay
from app.portfolio.valuation import Totals, Valuation, total, value_holding
from tests.builders import ACCOUNT, SIC, US, buy, entry, opening, sell, split


def test_reference_case_in_mxn():
    entries = [
        opening("2026-01-02"), buy("2026-01-05", "5", "120", fee="1.50", vat="0.24"),
        sell("2026-01-06", "3", "130", fee="1", vat="0.16"), split("2026-01-08", "1", "2"),
    ]
    holding = replay(entries)[ACCOUNT, SIC]
    v = value_holding(holding, D(60), D(1))
    assert (v.value, v.value_mxn) == (1440, 1440)
    assert (v.gain, v.gain_mxn, v.asset_effect_mxn, v.fx_effect_mxn) == (D("158.608"), D("158.608"), D("158.608"), 0)
    assert round_display(v.return_pct) == D("12.38")


@pytest.fixture
def dollars():
    return [buy("2026-01-05", "2", "100", listing_id=US, fx_to_base="18")]


def test_open_position_in_dollars_separates_the_exchange_effect(dollars):
    v = value_holding(replay(dollars)[ACCOUNT, US], D(110), D("17.5"))
    assert (v.value, v.value_mxn, v.gain, v.gain_mxn) == (220, 3850, 20, 250)
    assert (v.asset_effect_mxn, v.fx_effect_mxn) == (350, -100)
    assert round_display(v.return_pct) == D("6.94")


def test_sale_in_dollars_separates_the_exchange_effect(dollars):
    dollars.append(sell("2026-01-06", "1", "110", listing_id=US, fx_to_base="17.5"))
    holding = replay(dollars)[ACCOUNT, US]
    assert (holding.realized_mxn, holding.realized_asset_effect_mxn, holding.realized_fx_effect_mxn) == (125, 175, -50)
    assert value_holding(holding, D(110), D("17.5")).gain_mxn == 125


def test_effects_add_up_without_residue():
    h = Holding(quantity=D(3), cost=D("100"), cost_mxn=D("1833.3333333333"))
    v = value_holding(h, D("37.1234567891"), D("17.4321"))
    assert v.asset_effect_mxn + v.fx_effect_mxn == v.gain_mxn == v.value_mxn - h.cost_mxn


def test_missing_data_stays_missing():
    h = Holding(quantity=D(2), cost=D(200), cost_mxn=D(3600))
    assert value_holding(h, None, D(18)) == Valuation()
    without_rate = value_holding(h, D(110), None)
    assert (without_rate.value, without_rate.gain) == (220, 20)
    assert (without_rate.value_mxn, without_rate.gain_mxn, without_rate.fx_effect_mxn) == (None,) * 3


def test_unknown_cost_shows_value_but_no_gain():
    unknown = replay([entry("OPENING", "2026-01-02", listing_id=SIC, quantity="4")])[ACCOUNT, SIC]
    v = value_holding(unknown, D(10), D(1))
    assert (v.value_mxn, v.gain, v.gain_mxn, v.asset_effect_mxn, v.return_pct) == (40, None, None, None, None)


def test_no_return_over_zero_cost():
    v = value_holding(Holding(quantity=D(1)), D(10), D(1))
    assert (v.gain_mxn, v.return_pct) == (10, None)


def test_closed_position_is_worth_zero_without_a_price():
    v = value_holding(Holding(), None, None)
    assert (v.value, v.value_mxn, v.gain_mxn, v.return_pct) == (0, 0, 0, None)


def test_totals():
    a, b = Holding(D(1), D(100), D(100)), Holding(D(1), D(300), D(300))
    result = total([(h, value_holding(h, D(200), D(1))) for h in (a, b)])
    assert result == Totals(cost_mxn=D(400), gain_mxn=D(0), return_pct=D(0))
    incomplete = total([(a, value_holding(a, D(200), D(1))), (b, value_holding(b, None, D(1)))])
    assert incomplete == Totals(cost_mxn=D(400), gain_mxn=None, return_pct=None)
