from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.core.decimals import Amount, Dec, round_display, to_text


class Model(BaseModel):
    value: Dec


class Money(BaseModel):
    value: Amount


@pytest.mark.parametrize("bad", [1.5, 1, True, "1e3", "NaN", "Infinity", "1,000", "", " 1", "1.12345678901", "9" * 19])
def test_only_plain_decimal_text_is_accepted(bad):
    with pytest.raises(ValidationError):
        Model(value=bad)


def test_round_trip_is_exact_text():
    assert Model.model_validate_json('{"value":"0.1000000001"}').model_dump_json() == '{"value":"0.1000000001"}'


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1000.0000000000", "1000"), ("1281.3920", "1281.392"), ("-0.0000", "0"), ("1E+3", "1000"),
     ("0.00000000005", "0.0000000001"), ("33.333333333333333", "33.3333333333")],
)
def test_text_has_no_exponent_nor_noise(value, expected):
    assert to_text(Decimal(value)) == expected


def test_display_rounds_half_up():
    assert round_display(Decimal("2.345")) == Decimal("2.35")
    assert round_display(Decimal("-2.345")) == Decimal("-2.35")


def test_cash_only_accepts_cents():
    assert Money(value="10.25").value == Decimal("10.25")
    with pytest.raises(ValidationError):
        Money(value="10.255")
