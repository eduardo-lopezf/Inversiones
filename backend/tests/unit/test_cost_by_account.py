import uuid
from decimal import Decimal as D

import pytest

from app.ledger.cost import InsufficientPosition, replay
from tests.builders import ACCOUNT, SIC, US, buy, opening, sell

SECOND = uuid.UUID(int=2)


def test_selling_in_one_account_does_not_touch_the_other():
    """Fintrack descuenta de la primera cuenta con saldo; aquí debe salir de la cuenta de la venta."""
    result = replay([
        opening(quantity="10", cost="1000"),
        opening(quantity="4", cost="800", account=SECOND),
        sell("2026-01-05", "3", "300", account=SECOND),
    ])
    assert (result[ACCOUNT, SIC].quantity, result[ACCOUNT, SIC].cost) == (D(10), D(1000))
    assert (result[SECOND, SIC].quantity, result[SECOND, SIC].cost, result[SECOND, SIC].realized) == (1, 200, 300)


def test_another_account_cannot_cover_a_sale():
    with pytest.raises(InsufficientPosition):
        replay([opening(), sell("2026-01-05", "1", "300", account=SECOND)])


def test_sic_and_us_listings_keep_separate_costs():
    result = replay([
        buy("2026-01-05", "2", "1800"),
        buy("2026-01-05", "2", "100", listing_id=US, fx_to_base="18"),
        sell("2026-01-06", "1", "2000"),
    ])
    assert (result[ACCOUNT, SIC].quantity, result[ACCOUNT, SIC].cost) == (1, 1800)
    assert (result[ACCOUNT, US].quantity, result[ACCOUNT, US].cost) == (2, 200)
