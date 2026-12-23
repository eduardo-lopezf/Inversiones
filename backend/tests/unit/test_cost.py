"""Caso de referencia de quickstart.md y variantes.

Parte de los casos se adapta de Fintrack, backend/apps/portfolio/tests/test_fifo.py (commit 7e340e3, MIT).
"""

from decimal import Decimal as D

import pytest

from app.ledger.cost import InsufficientPosition, replay
from app.ledger.positions import cash_balances
from tests.builders import ACCOUNT, SIC, US, buy, entry, opening, sell, split

REFERENCE = [
    lambda: opening(currency="MXN", amount="5000"),
    lambda: buy("2026-01-05", "5", "120", fee="1.50", vat="0.24"),
    lambda: sell("2026-01-06", "3", "130", fee="1.00", vat="0.16"),
    lambda: entry("DIVIDEND", "2026-01-07", listing_id=SIC, currency="MXN", amount="20", withholding="2"),
    lambda: split("2026-01-08", "1", "2"),
    lambda: entry("DEPOSIT", "2026-01-09", currency="MXN", amount="1000"),
]


def holding(entries, listing=SIC):
    return replay(entries)[ACCOUNT, listing]


@pytest.mark.parametrize(
    ("steps", "quantity", "cost", "cash"),
    [(1, "10", "1000", "5000"), (2, "15", "1601.74", "4398.26"), (3, "12", "1281.392", "4787.10"),
     (4, "12", "1281.392", "4805.10"), (5, "24", "1281.392", "4805.10"), (6, "24", "1281.392", "5805.10")],
)
def test_reference_case_step_by_step(steps, quantity, cost, cash):
    entries = [make() for make in REFERENCE[:steps]]
    h = holding(entries)
    assert (h.quantity, h.cost, h.cost_mxn) == (D(quantity), D(cost), D(cost))
    assert cash_balances(entries)[ACCOUNT, "MXN"].total == D(cash)


def test_reference_case_realized_gain():
    h = holding([make() for make in REFERENCE])
    assert h.realized == h.realized_mxn == h.realized_asset_effect_mxn == D("68.492")
    assert h.realized_fx_effect_mxn == 0


def test_a_purchase_before_a_split_recorded_later_is_also_split():
    entries = [make() for make in REFERENCE[:5]]
    entries.append(buy("2026-01-07", "1", "100"))
    assert holding(entries).quantity == 26


def test_a_split_applies_before_the_operations_of_its_day():
    assert holding([opening(), buy("2026-01-08", "1", "50"), split("2026-01-08", "1", "2")]).quantity == 21


def test_reverse_split_keeps_total_cost():
    h = holding([opening(), split("2026-01-08", "10", "1")])
    assert (h.quantity, h.cost) == (D(1), D(1000))


def test_unknown_cost_is_never_invented():
    entries = [opening(cost=None), buy("2026-01-05", "10", "120"), sell("2026-01-06", "5", "130")]
    h = holding(entries)
    assert h.quantity == 15
    assert h.cost is h.cost_mxn is h.realized is h.realized_mxn is None


def test_cost_is_known_again_after_selling_everything():
    h = holding([opening(cost=None), sell("2026-01-05", "10", "130"), buy("2026-01-06", "2", "100")])
    assert h.cost == 200
    assert h.realized is None


def test_selling_everything_leaves_no_residue():
    entries = [opening(quantity="3", cost="100"), *(sell(f"2026-01-0{d}", "1", "50") for d in (2, 3, 4))]
    h = holding(entries)
    assert (h.quantity, h.cost) == (0, 0)
    assert abs(h.realized - 50) < D("1e-20")


def test_overselling_is_explained():
    with pytest.raises(InsufficientPosition) as error:
        replay([opening(), sell("2026-01-05", "12", "130")])
    assert (error.value.available, error.value.requested) == (D(10), D(12))


def test_overselling_is_checked_on_every_date():
    with pytest.raises(InsufficientPosition):
        replay([opening(), sell("2026-01-05", "12", "130"), buy("2026-01-06", "5", "100")])


def test_foreign_currency_effects_add_up():
    usd = [buy("2026-01-05", "2", "100", listing_id=US, fx_to_base="18")]
    h = holding(usd, US)
    assert (h.cost, h.cost_mxn) == (D(200), D(3600))
    h = holding([*usd, sell("2026-01-06", "1", "110", listing_id=US, fx_to_base="17.50")], US)
    assert (h.cost, h.cost_mxn, h.realized) == (D(100), D(1800), D(10))
    assert (h.realized_mxn, h.realized_asset_effect_mxn, h.realized_fx_effect_mxn) == (D(125), D(175), D(-50))


def test_available_cash_waits_for_settlement_and_reserves_purchases():
    entries = [
        entry("DEPOSIT", "2026-01-01", currency="MXN", amount="1000"),
        opening(),
        sell("2026-01-05", "1", "100", settlement_date="2026-01-06"),
        buy("2026-01-05", "1", "300", settlement_date="2026-01-06"),
    ]
    from datetime import date

    traded = cash_balances(entries, as_of=date(2026, 1, 5))[ACCOUNT, "MXN"]
    assert (traded.total, traded.available) == (D(800), D(700))
    settled = cash_balances(entries, as_of=date(2026, 1, 6))[ACCOUNT, "MXN"]
    assert (settled.total, settled.available) == (D(800), D(800))
