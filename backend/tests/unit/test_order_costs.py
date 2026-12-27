"""Caso de quickstart.md de 003."""

from decimal import Decimal as D

import pytest

from app.trading.costs import cost, in_mxn, reserve

RATES = D("0.0025"), D("0.16")


@pytest.mark.parametrize(
    ("side", "quantity", "price", "expected"),
    [("BUY", "19", "500", ("9500.00", "23.75", "3.80", "9527.55")),
     ("SELL", "40", "250", ("10000.00", "25.00", "4.00", "9971.00")),
     ("BUY", "10", "500", ("5000.00", "12.50", "2.00", "5014.50")),
     ("BUY", "9", "499.80", ("4498.20", "11.25", "1.80", "4511.25")),
     ("BUY", "11", "500", ("5500.00", "13.75", "2.20", "5515.95"))],
)
def test_reference_costs(side, quantity, price, expected):
    c = cost(side, D(quantity), D(price), *RATES)
    assert (c.gross, c.commission, c.vat, c.total) == tuple(map(D, expected))
    assert c.gross_mxn == c.gross


def test_each_part_is_rounded_to_cents_half_up():
    c = cost("BUY", D(1), D("1.0050"), D("0.05"), D("0.5"))
    assert (c.gross, c.commission, c.vat) == (D("1.01"), D("0.05"), D("0.03"))


def test_dollars_consume_the_limit_in_pesos():
    c = cost("BUY", D(10), D(50), *RATES, D(18))
    assert (c.gross, c.gross_mxn) == (D(500), D(9000))
    assert in_mxn(D("0.05"), D("17.5")) == D("0.88") and in_mxn(D(5), None) == D(5)


def test_a_purchase_reserves_cash_and_a_sale_reserves_shares():
    bought, sold = reserve("BUY", D(9), D(500), *RATES), reserve("SELL", D(9), D(500), *RATES)
    assert (bought.cash, bought.quantity) == (D("4513.05"), 0)
    assert (sold.cash, sold.quantity) == (0, D(9))
    assert reserve("BUY", D(0), D(500), *RATES).cash == 0
