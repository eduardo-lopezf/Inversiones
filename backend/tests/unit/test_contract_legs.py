import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.core.errors import Problem
from app.ledger.cost import replay
from app.ledger.legs import build_entry, reversal_of
from app.ledger.positions import cash_balances
from app.ledger.schemas import TransactionInput
from tests.builders import ACCOUNT, CONTRACT, contract_entry

DAY = "2026-02-15"


def legs(type_, **fields):
    return [(leg.kind, leg.category, leg.currency, leg.amount) for leg in contract_entry(type_, DAY, **fields).legs]


def rejected(type_, **fields):
    data = TransactionInput.model_validate(
        {"account_id": ACCOUNT, "type": type_, "trade_date": DAY, "contract_id": CONTRACT, **fields})
    with pytest.raises(Problem) as error:
        build_entry(data, "MXN")
    return set(error.value.fields)


def test_placement_moves_cash_into_the_contract():
    assert legs("PLACEMENT", principal="1000") == [
        ("CONTRACT", "principal", "MXN", D(1000)), ("CASH", "principal", "MXN", D(-1000))]


def test_interest():
    assert legs("INTEREST", interest="9.30", withholding="0.92") == [
        ("CASH", "income", "MXN", D("9.30")), ("CASH", "withholding", "MXN", D("-0.92"))]


def test_redemption_with_and_without_interest():
    assert legs("REDEMPTION", principal="1000", interest="9", withholding="1") == [
        ("CONTRACT", "principal", "MXN", D(-1000)), ("CASH", "principal", "MXN", D(1000)),
        ("CASH", "income", "MXN", D(9)), ("CASH", "withholding", "MXN", D(-1))]
    assert len(legs("REDEMPTION", principal="1000")) == 2


def test_an_opening_with_a_contract_does_not_move_cash():
    assert legs("OPENING", principal="1000") == [("CONTRACT", "opening", "MXN", D(1000))]


def test_required_and_foreign_fields():
    assert rejected("PLACEMENT") == {"principal"}
    assert rejected("INTEREST", principal="1") == {"interest", "principal"}
    assert rejected("REDEMPTION", interest="1") == {"principal"}
    assert rejected("PLACEMENT", principal="1", scheduled_date=DAY) == {"scheduled_date"}
    assert rejected("INTEREST", interest="1", currency="MXN", settlement_date=DAY) == {"currency", "settlement_date"}
    assert rejected("OPENING", principal="1", currency="MXN", amount="5") == {"currency", "amount"}
    assert rejected("DEPOSIT", currency="MXN", amount="1") == {"contract_id"}


def test_amounts_out_of_range():
    assert rejected("PLACEMENT", principal="0") == {"principal"}
    assert rejected("INTEREST", interest="0") == {"interest"}
    assert rejected("INTEREST", interest="1", withholding="-1") == {"withholding"}
    assert rejected("INTEREST", interest="1", withholding="1.01") == {"withholding"}
    assert rejected("REDEMPTION", principal="10", interest="1", withholding="11.01") == {"withholding"}
    with pytest.raises(ValidationError):
        legs("INTEREST", interest="1.005")


def test_a_contract_is_required():
    data = TransactionInput(account_id=ACCOUNT, type="INTEREST", trade_date=DAY, interest="1")
    with pytest.raises(Problem) as error:
        build_entry(data, None)
    assert set(error.value.fields) == {"contract_id"}


def test_a_reversal_keeps_the_contract_and_its_date():
    original = contract_entry("INTEREST", "2026-02-16", interest="9", withholding="1", scheduled_date=DAY)
    reversal = reversal_of(original)
    assert (reversal.contract_id, reversal.scheduled_date) == (CONTRACT, date(2026, 2, 15))
    assert [leg.amount for leg in reversal.legs] == [-9, 1]


def test_etf_positions_ignore_contracts_and_cash_does_not_count_the_principal():
    entries = [contract_entry("PLACEMENT", DAY, principal="1000"), contract_entry("INTEREST", DAY, interest="9")]
    assert replay(entries) == {}
    assert cash_balances(entries)[ACCOUNT, "MXN"].total == -991
    reversal = reversal_of(entries[0]).stored(uuid.uuid4(), 10_000)
    assert cash_balances([*entries, reversal])[ACCOUNT, "MXN"].total == 9
