"""Caso de referencia de 001 y lo que la API responde sobre él. Sus cifras no deben cambiar (002, SC-007)."""

import re

from tests.ledger_api import API, create_account, create_listing, record
from tests.market_api import price, rate

DAY = "2026-01-09"
# Cambian en cada ejecución
VOLATILE = re.compile(r"(^|_)ids?$|_at$")


def build(ws) -> str:
    account = create_account(ws)
    sic = create_listing(ws, "REF")
    instrument = ws.client.get(f"{API}/instruments").json()[0]["id"]
    us = create_listing(ws, "REF", "US", "USD", instrument)
    fx = {"fx_to_base": "18", "fx_date": "2026-01-05", "fx_source": "Prueba"}
    record(ws, account, "OPENING", "2026-01-02", listing_id=sic, quantity="10", opening_cost="1000",
           currency="MXN", amount="5000")
    record(ws, account, "DEPOSIT", "2026-01-02", currency="USD", amount="200")
    record(ws, account, "BUY", "2026-01-05", listing_id=sic, quantity="5", unit_price="120", fee="1.50", vat="0.24")
    record(ws, account, "BUY", "2026-01-05", listing_id=us, quantity="2", unit_price="100", **fx)
    record(ws, account, "SELL", "2026-01-06", listing_id=sic, quantity="3", unit_price="130", fee="1", vat="0.16",
           settlement_date="2026-01-08")
    record(ws, account, "DIVIDEND", "2026-01-07", listing_id=sic, currency="MXN", amount="20", withholding="2")
    record(ws, account, "SPLIT", "2026-01-08", listing_id=sic, split_from="1", split_to="2")
    record(ws, account, "DEPOSIT", DAY, currency="MXN", amount="1000")
    price(ws, sic, DAY, "60")
    price(ws, us, DAY, "110")
    rate(ws, DAY, "17.5")
    # Con una diferencia a propósito: 10 pesos menos
    body = {"account_id": account, "as_of": DAY, "cash": [{"currency": "MXN", "total": "5795.10"}],
            "securities": [{"listing_id": sic, "quantity": "24"}, {"listing_id": us, "quantity": "2"}]}
    assert ws.client.post(f"{API}/reconciliations", json=body).status_code == 201
    return account


def stable(value):
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items() if not VOLATILE.search(k)}
    return [stable(v) for v in value] if isinstance(value, list) else value


def collect(ws) -> dict:
    def get(path, **params):
        response = ws.client.get(f"{API}/{path}", params=params)
        assert response.status_code == 200, response.text
        return stable(response.json())

    return {
        "portfolio": get("portfolio", as_of=DAY),
        "portfolio_sic": get("portfolio", as_of=DAY, market="SIC"),
        "portfolio_before_split": get("portfolio", as_of="2026-01-07"),
        "transactions": get("transactions"),
        "income": get("income", **{"from": "2026-01-01", "to": "2026-12-31"}),
        "reconciliations": get("reconciliations"),
    }
