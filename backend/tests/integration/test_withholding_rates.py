"""Tasas de ISR: por país fiscal y año, con la propia sobre la compartida (002/research.md R5)."""

from decimal import Decimal as D

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import workspace_tx
from app.core.errors import Problem
from app.fixed_income import rates
from app.identity.context import Context


@pytest.fixture
def ctx(ws):
    return Context(ws.user_id, ws.id)


def current(ctx):
    with ctx.tx() as db:
        return {year: row.rate for year, row in rates.current(db).items()}


def test_the_verified_rates_come_with_their_source(ctx):
    with ctx.tx() as db:
        found = rates.current(db)
    assert {y: r.rate for y, r in found.items()} == {2026: D("0.0090"), 2027: D("0.0068")}
    assert all(r.workspace_id is None and "diputados.gob.mx" in r.source for r in found.values())


def test_a_missing_year_is_not_replaced_by_another(ctx):
    assert 2025 not in current(ctx)


def test_an_own_rate_wins_and_the_latest_correction_counts(ctx, other):
    rates.record(ctx, 2026, D("0.01"), "Mi contrato")
    rates.record(ctx, 2026, D("0.011"), "Corrección")
    rates.record(ctx, 2025, D("0.005"), "Ley de Ingresos 2025")
    assert current(ctx) == {2025: D("0.005"), 2026: D("0.011"), 2027: D("0.0068")}
    assert current(Context(other.user_id, other.id)) == {2026: D("0.009"), 2027: D("0.0068")}


def test_the_rate_follows_the_tax_country(ctx, superuser):
    with superuser.begin() as connection:
        connection.execute(text("UPDATE workspace SET tax_country = 'US' WHERE id = :w"), {"w": ctx.workspace_id})
    assert current(ctx) == {}
    rates.record(ctx, 2026, D("0.02"), "Prueba")
    assert current(ctx) == {2026: D("0.02")}


@pytest.mark.parametrize("rate", ["-0.1", "1.01"])
def test_a_rate_is_a_fraction(ctx, rate):
    with pytest.raises(Problem) as error:
        rates.record(ctx, 2026, D(rate), "Prueba")
    assert set(error.value.fields) == {"rate"}


def test_a_workspace_cannot_add_shared_rates(ws):
    with pytest.raises(DBAPIError, match="row-level security"), workspace_tx(ws.id) as db:
        db.execute(text("INSERT INTO withholding_rate (id, country, year, rate, source) "
                        "VALUES (gen_random_uuid(), 'MX', 2030, 0.5, 'x')"))
