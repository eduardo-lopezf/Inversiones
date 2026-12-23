from datetime import date
from decimal import Decimal as D

import pytest

from app.reconciliation.compare import calculated_balances, compare, status_of
from tests.builders import SIC, US, buy, entry, opening, sell

DAY = date(2026, 1, 10)
SECURITY, TOTAL, AVAILABLE = "SECURITY", "CASH_TOTAL", "CASH_AVAILABLE"


def result(observed, calculated):
    items = compare(observed, calculated)
    return {(i.kind, i.key): i.difference for i in items}, status_of(items)


def test_everything_matches():
    balances = {(SECURITY, SIC): D(24), (TOTAL, "MXN"): D("5805.10"), (AVAILABLE, "MXN"): D("5805.10")}
    differences, status = result(balances, balances)
    assert status == "balanced"
    assert set(differences.values()) == {0} and len(differences) == 3


def test_a_missing_dividend_shows_its_exact_amount():
    differences, status = result({(TOTAL, "MXN"): D("5805.10")}, {(TOTAL, "MXN"): D("5787.10")})
    assert (differences, status) == ({(TOTAL, "MXN"): D("18.00")}, "differences")


@pytest.mark.parametrize(
    ("observed", "status"),
    [("100.00", "balanced"), ("100.01", "balanced"), ("99.99", "balanced"), ("100.02", "differences"),
     ("99.98", "differences")],
)
def test_cash_tolerance_is_one_cent(observed, status):
    for kind in (TOTAL, AVAILABLE):
        assert result({(kind, "MXN"): D(observed)}, {(kind, "MXN"): D(100)})[1] == status


def test_shares_have_no_tolerance():
    assert result({(SECURITY, SIC): D("10.0000000001")}, {(SECURITY, SIC): D(10)})[1] == "differences"


def test_what_the_user_did_not_capture_is_a_difference():
    calculated = {(SECURITY, SIC): D(3), (SECURITY, US): D(0), (TOTAL, "MXN"): D(50), (TOTAL, "USD"): D(0)}
    items = compare({(TOTAL, "MXN"): D(50)}, calculated)
    missing = [i for i in items if i.observed is None]
    assert [(i.kind, i.key, i.calculated, i.difference) for i in missing] == [(SECURITY, SIC, D(3), D(-3))]
    assert status_of(items) == "differences"


def test_uncaptured_cash_is_a_difference_but_available_is_optional():
    calculated = {(TOTAL, "MXN"): D(50), (AVAILABLE, "MXN"): D(20)}
    assert result({}, calculated)[0] == {(TOTAL, "MXN"): D(-50)}
    assert result({(TOTAL, "MXN"): D(50)}, calculated)[1] == "balanced"


def test_a_position_unknown_to_the_ledger_is_a_difference():
    assert result({(SECURITY, SIC): D(2)}, {})[0] == {(SECURITY, SIC): D(2)}


def test_balances_use_trade_and_settlement_dates():
    entries = [
        opening(currency="MXN", amount="1000"),
        sell("2026-01-10", "1", "100", settlement_date="2026-01-12"),
        buy("2026-01-10", "2", "50", settlement_date="2026-01-12"),
        entry("DEPOSIT", "2026-01-11", currency="MXN", amount="7"),
    ]
    assert calculated_balances(entries, DAY) == {
        (SECURITY, SIC): D(11), (TOTAL, "MXN"): D(1000), (AVAILABLE, "MXN"): D(900),
    }
