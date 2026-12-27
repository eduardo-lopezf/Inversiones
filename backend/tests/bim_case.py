"""Caso de referencia de 002 y lo que la API responde sobre él. Agregar órdenes no debe cambiar sus cifras (003)."""

from tests.banamex_case import stable
from tests.contracts_api import bim_account, cede, certificate, get, prlv, record_contract

DAY = "2026-04-16"
YEAR = {"start": "2026-01-01", "end": "2026-12-31"}


def build(ws) -> str:
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    # Falta el interés de marzo
    payments = [p for p in cede(account)["payments"] if p["trade_date"] != "2026-03-15"]
    contract = record_contract(ws, cede(account, payments))
    assert certificate(ws, account).status_code == 201
    body = {"account_id": account, "as_of": DAY, "cash": [{"currency": "MXN", "total": "134737.09"}],
            "securities": [], "contracts": [{"contract_id": contract["id"], "principal": "120000"}]}
    response = ws.client.post("/api/v1/reconciliations", json=body)
    assert response.status_code == 201, response.text
    return account


def collect(ws) -> dict:
    # Un periodo ya transcurrido: lo vencido depende del día en que corre la prueba
    calendar = get(ws, "/payment-calendar", start="2026-01-01", end="2026-04-30")
    return stable({
        "portfolio": get(ws, "/portfolio", as_of=DAY),
        "contracts": get(ws, "/contracts", as_of=DAY),
        "calendar": {k: v for k, v in calendar.items() if k in ("items", "totals")},
        "interest": get(ws, "/interest", **YEAR),
        "certificates": get(ws, "/tax-certificates"),
        "transactions": get(ws, "/transactions"),
        "reconciliations": get(ws, "/reconciliations"),
    })
