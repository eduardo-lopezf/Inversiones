from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.core.errors import Problem
from app.ledger.legs import build_entry, reversal_of
from app.ledger.schemas import TransactionInput
from tests.builders import ACCOUNT, FX, SIC, US, entry

DAY = "2026-01-05"


def legs(type_, **fields):
    return [
        (leg.kind, leg.category, leg.currency or leg.quantity, leg.amount if leg.kind == "CASH" else leg.cost_amount)
        for leg in entry(type_, DAY, **fields).legs
    ]


def rejected(type_, listing_currency=None, **fields):
    data = TransactionInput.model_validate({"account_id": ACCOUNT, "type": type_, "trade_date": DAY, **fields})
    with pytest.raises(Problem) as error:
        build_entry(data, listing_currency)
    assert error.value.status == 422
    return set(error.value.fields)


SECURITY = {"listing_id": SIC, "quantity": "5", "unit_price": "120"}


def test_buy():
    assert legs("BUY", **SECURITY, fee="1.50", vat="0.24") == [
        ("SECURITY", "principal", D(5), None),
        ("CASH", "principal", "MXN", D(-600)), ("CASH", "fee", "MXN", D("-1.50")), ("CASH", "vat", "MXN", D("-0.24")),
    ]


def test_sell():
    assert legs("SELL", **SECURITY, fee="1", vat="0.16", withholding="3") == [
        ("SECURITY", "principal", D(-5), None), ("CASH", "principal", "MXN", D(600)), ("CASH", "fee", "MXN", D(-1)),
        ("CASH", "vat", "MXN", D("-0.16")), ("CASH", "withholding", "MXN", D(-3)),
    ]


def test_cash_moves_in_cents():
    assert legs("BUY", listing_id=SIC, quantity="3", unit_price="33.335")[1] == \
        ("CASH", "principal", "MXN", D("-100.01"))


def test_opening_with_and_without_cost():
    assert legs("OPENING", listing_id=SIC, quantity="10", opening_cost="1000", currency="MXN", amount="50") == [
        ("SECURITY", "opening", D(10), D(1000)), ("CASH", "opening", "MXN", D(50))]
    assert legs("OPENING", listing_id=SIC, quantity="10") == [("SECURITY", "opening", D(10), None)]


def test_income_and_cash_movements():
    assert legs("DIVIDEND", listing_id=SIC, currency="MXN", amount="20", withholding="2") == [
        ("SECURITY", "income", D(0), None), ("CASH", "income", "MXN", D(20)), ("CASH", "withholding", "MXN", D(-2))]
    assert legs("FEE", currency="MXN", amount="10", vat="1.60") == [
        ("CASH", "fee", "MXN", D(-10)), ("CASH", "vat", "MXN", D("-1.60"))]
    assert legs("TAX", currency="MXN", amount="10") == [("CASH", "withholding", "MXN", D(-10))]
    assert legs("DEPOSIT", currency="USD", amount="10") == [("CASH", "transfer", "USD", D(10))]
    assert legs("WITHDRAWAL", currency="USD", amount="10") == [("CASH", "transfer", "USD", D(-10))]


def test_currency_conversion():
    assert legs("FX_CONVERSION", currency="MXN", amount="1800", to_currency="USD", to_amount="100", fee="5") == [
        ("CASH", "conversion", "MXN", D(-1800)), ("CASH", "conversion", "USD", D(100)), ("CASH", "fee", "MXN", D(-5))]


def test_split_stores_the_ratio_and_no_shares():
    built = entry("SPLIT", DAY, listing_id=SIC, split_from="1", split_to="2")
    assert (built.split_from, built.split_to) == (1, 2)
    assert [(leg.category, leg.quantity) for leg in built.legs] == [("split", 0)]


def test_reversal_has_exactly_the_opposite_legs():
    original = entry("BUY", DAY, **SECURITY, fee="1.50", vat="0.24", settlement_date="2026-01-06")
    reversal = reversal_of(original)
    assert [(leg.category, leg.quantity, leg.amount) for leg in reversal.legs] == [
        ("principal", D(-5), None), ("principal", None, D(600)), ("fee", None, D("1.50")), ("vat", None, D("0.24"))]
    assert reversal.reverses_id == original.id and reversal.settlement_date == date(2026, 1, 6)


@pytest.mark.parametrize(
    ("type_", "fields", "expected"),
    [
        ("BUY", {}, {"listing_id", "quantity", "unit_price"}),
        ("SELL", {}, {"listing_id", "quantity", "unit_price"}),
        ("OPENING", {}, {"listing_id"}),
        ("DIVIDEND", {}, {"listing_id", "currency", "amount"}),
        ("FEE", {}, {"currency", "amount"}),
        ("TAX", {}, {"currency", "amount"}),
        ("DEPOSIT", {}, {"currency", "amount"}),
        ("WITHDRAWAL", {}, {"currency", "amount"}),
        ("FX_CONVERSION", {}, {"currency", "amount", "to_currency", "to_amount"}),
        ("SPLIT", {}, {"listing_id", "split_from", "split_to"}),
        ("DEPOSIT", {"currency": "MXN", "amount": "0"}, {"amount"}),
        ("DEPOSIT", {"currency": "MXN", "amount": "-5"}, {"amount"}),
        ("DEPOSIT", {"currency": "MXN", "amount": "5", "quantity": "1"}, {"quantity"}),
        ("OPENING", {"currency": "MXN"}, {"amount"}),
    ],
)
def test_required_and_foreign_fields(type_, fields, expected):
    assert rejected(type_, **fields) == expected


def test_same_currency_conversion_and_neutral_split_are_rejected():
    assert rejected("FX_CONVERSION", currency="MXN", amount="1", to_currency="MXN", to_amount="1") == {"to_currency"}
    assert rejected("SPLIT", "MXN", listing_id=SIC, split_from="2", split_to="2") == {"split_to"}


def test_trades_use_the_listing_currency():
    assert rejected("BUY", "MXN", **SECURITY, currency="USD") == {"currency"}


@pytest.mark.parametrize("type_", ["BUY", "SELL"])
def test_usd_trades_require_rate_date_and_source(type_):
    usd = {"listing_id": US, "quantity": "1", "unit_price": "100"}
    assert rejected(type_, "USD", **usd) == {"fx_to_base", "fx_date", "fx_source"}
    assert rejected(type_, "USD", **usd, fx_to_base="18") == {"fx_date", "fx_source"}
    assert rejected(type_, "USD", **usd, fx_to_base="0", **FX) == {"fx_to_base"}


def test_usd_opening_requires_rate_only_with_known_cost():
    usd = {"listing_id": US, "quantity": "1"}
    assert rejected("OPENING", "USD", **usd, opening_cost="100") == {"fx_to_base", "fx_date", "fx_source"}
    assert entry("OPENING", DAY, **usd).fx_to_base is None


def test_mxn_trades_do_not_accept_a_rate():
    assert rejected("BUY", "MXN", **SECURITY, fx_to_base="18", **FX) == {"fx_to_base", "fx_date", "fx_source"}


def test_settlement_cannot_precede_the_trade():
    assert rejected("BUY", "MXN", **SECURITY, settlement_date="2026-01-04") == {"settlement_date"}


def test_reversals_cannot_be_captured_directly():
    with pytest.raises(ValidationError):
        TransactionInput.model_validate({"account_id": ACCOUNT, "type": "REVERSAL", "trade_date": DAY})
