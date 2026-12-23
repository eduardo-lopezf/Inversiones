"""FIX de Banxico con respuestas simuladas. Ninguna prueba sale a la red."""

import json
from datetime import date

import pytest

from app.market_data import banxico
from tests.ledger_api import API, create_account, record
from tests.market_api import portfolio, rate


def answer(*data, status=200):
    body = {"bmx": {"series": [{"idSerie": "SF43718", "titulo": "FIX", "datos": [
        {"fecha": day, "dato": value} for day, value in data
    ]}]}}
    return status, json.dumps(body).encode()


@pytest.fixture
def bank(monkeypatch):
    class Bank:
        response = answer(("08/01/2026", "17.5000"), ("09/01/2026", "N/E"), ("12/01/2026", "17.6123"))
        calls = []

        def __call__(self, path, token):
            self.calls.append((path, token))
            if isinstance(self.response, Exception):
                raise self.response
            return self.response

    simulated = Bank()
    simulated.calls = []
    monkeypatch.setenv("BANXICO_TOKEN", "ficticio")
    monkeypatch.setattr(banxico, "request", simulated)
    return simulated


def refresh(ws):
    return ws.client.post(f"{API}/fx-rates/refresh")


@pytest.fixture
def dollars(ws):
    record(ws, create_account(ws), "DEPOSIT", "2026-01-02", amount="100", currency="USD")


def test_refresh_adds_rates_and_skips_missing_days(ws, dollars, bank):
    result = refresh(ws).json()
    assert result["added"] == 2
    assert (result["latest"]["value"], result["latest"]["date"]) == ("17.6123", "2026-01-12")
    path, token = bank.calls[0]
    assert token == "ficticio" and path.startswith("/SieAPIRest/service/v1/series/SF43718/datos/2025-12-23/")
    # El día sin publicar usa el anterior
    body = portfolio(ws, as_of="2026-01-09")
    assert body["total_mxn"] == "1750"
    assert body["fx"] == {"value": "17.5", "date": "2026-01-08", "source": banxico.SOURCE, "stale": False}


def test_repeating_does_not_duplicate_and_corrections_are_added(ws, dollars, bank, rows):
    refresh(ws)
    assert refresh(ws).json()["added"] == 0
    # La segunda consulta solo revisa los días recientes
    assert "/datos/2026-01-05/" in bank.calls[1][0]
    bank.response = answer(("12/01/2026", "17.7000"))
    assert refresh(ws).json()["added"] == 1
    assert len(rows("SELECT 1 FROM fx_rate WHERE workspace_id = :w", w=ws.id)) == 3


def test_an_older_transaction_extends_the_history(ws, dollars, bank):
    refresh(ws)
    record(ws, create_account(ws, "Otra"), "DEPOSIT", "2025-06-20", amount="1", currency="USD")
    refresh(ws)
    assert "/datos/2025-06-10/" in bank.calls[1][0]


def test_a_manual_correction_survives_the_next_refresh(ws, dollars, bank):
    refresh(ws)
    rate(ws, "2026-01-12", "18")
    assert refresh(ws).json()["added"] == 0
    assert portfolio(ws, as_of="2026-01-12")["fx"]["value"] == "18"


@pytest.mark.parametrize(
    "response",
    [(400, b'{"error": {"mensaje": "Token ficticio"}}'), (500, b""), (200, b"<html>"), (200, b'{"bmx": {}}'),
     (200, b"[]"), answer(("12/01/2026", "abc")), answer(("12/01/2026", "0")), answer(("2026-01-12", "17")),
     OSError("sin red ficticio")],
)
def test_failures_are_explained_and_save_nothing(ws, dollars, bank, rows, response):
    bank.response = response
    failed = refresh(ws)
    assert (failed.status_code, failed.json()["code"]) == (502, "banxico_unavailable")
    assert "ficticio" not in failed.text
    assert rows("SELECT 1 FROM fx_rate WHERE workspace_id = :w", w=ws.id) == []
    assert portfolio(ws)["complete"] is False


def test_a_period_without_data_is_not_an_error(ws, bank):
    bank.response = 200, b'{"bmx": {"series": [{"idSerie": "SF43718", "titulo": "FIX"}]}}'
    assert refresh(ws).json() == {"added": 0, "latest": None}


def test_without_a_token_nothing_is_requested(ws, bank, monkeypatch):
    monkeypatch.delenv("BANXICO_TOKEN")
    missing = refresh(ws)
    assert (missing.status_code, missing.json()["code"], bank.calls) == (409, "banxico_token_missing", [])


def test_thousands_separator_and_dates():
    status, body = answer(("02/01/2026", "1,017.25"))
    assert [(day, str(value)) for day, value in banxico.parse(status, body)] == [(date(2026, 1, 2), "1017.25")]
