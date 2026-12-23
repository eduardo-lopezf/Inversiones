import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.database import workspace_tx
from tests.ledger_api import create_account, create_listing, record
from tests.market_api import portfolio, price, rate


@pytest.fixture
def listing(ws):
    listing = create_listing(ws, "DEMO")
    record(ws, create_account(ws), "OPENING", "2026-01-02", listing_id=listing, quantity="2")
    return listing


def quote(ws, as_of):
    return portfolio(ws, as_of=as_of)["positions"][0]["price"]


def test_a_non_business_day_uses_the_previous_close(ws, listing):
    price(ws, listing, "2026-01-09", "50")
    price(ws, listing, "2026-01-12", "60")
    assert quote(ws, "2026-01-11") == {"value": "50", "date": "2026-01-09", "source": "Bancanet", "stale": False}
    assert quote(ws, "2026-01-12")["value"] == "60"
    assert quote(ws, "2026-01-08") is None


def test_stale_after_seven_days(ws, listing):
    price(ws, listing, "2026-01-05", "50")
    assert quote(ws, "2026-01-12")["stale"] is False
    assert quote(ws, "2026-01-13")["stale"] is True


def test_a_correction_keeps_the_previous_price(ws, listing, rows):
    price(ws, listing, "2026-01-09", "50")
    price(ws, listing, "2026-01-09", "55")
    assert quote(ws, "2026-01-09")["value"] == "55"
    assert len(rows("SELECT 1 FROM price WHERE listing_id = :l", l=listing)) == 2


def test_own_data_wins_over_shared_data_of_the_same_date(ws, other, superuser):
    # Fecha exclusiva de esta prueba: un dato compartido lo ven todos los espacios
    def shared(day, value):
        with superuser.begin() as db:
            db.execute(
                text("INSERT INTO fx_rate (id, rate_date, rate, source) VALUES (:i, :d, :r, 'Compartida')"),
                {"i": uuid.uuid4(), "d": day, "r": value},
            )

    account = create_account(ws)
    record(ws, account, "DEPOSIT", "1990-01-02", amount="10", currency="USD")
    rate(ws, "1990-03-05", "2.5")
    try:
        shared("1990-03-05", 3)
        assert portfolio(ws, as_of="1990-03-05")["total_mxn"] == "25"
        shared("1990-03-06", 3)
        assert portfolio(ws, as_of="1990-03-06")["total_mxn"] == "30"
    finally:
        with superuser.begin() as db:
            db.execute(text("DELETE FROM fx_rate WHERE workspace_id IS NULL"))


def test_prices_are_private_and_cannot_be_edited(ws, other, listing):
    price(ws, listing, "2026-01-09", "50")
    with workspace_tx(other.id) as db:
        assert db.execute(text("SELECT count(*) FROM price")).scalar() == 0
    for sql in ("UPDATE price SET value = 1", "DELETE FROM price", "UPDATE fx_rate SET rate = 1"):
        with pytest.raises(ProgrammingError), workspace_tx(ws.id) as db:
            db.execute(text(sql))


def test_the_price_currency_must_match_the_listing(ws, listing):
    with pytest.raises(ProgrammingError), workspace_tx(ws.id) as db:
        db.execute(
            text("INSERT INTO price (id, workspace_id, listing_id, price_date, value, currency, source, kind) "
                 "VALUES (:i, :w, :l, '2026-01-09', 1, 'USD', 'x', 'manual')"),
            {"i": uuid.uuid4(), "w": ws.id, "l": listing},
        )


