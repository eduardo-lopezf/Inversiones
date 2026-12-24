"""Atajos para probar el libro a través de la API."""

import uuid

API = "/api/v1"


def create_account(ws, alias="Bolsa"):
    response = ws.client.post(f"{API}/accounts", json={"institution_code": "BANAMEX", "alias": alias, "last4": "1234"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_listing(ws, ticker=None, market="SIC", currency="MXN", instrument_id=None):
    if instrument_id is None:
        response = ws.client.post(f"{API}/instruments", json={"name": "ETF Ejemplo"})
        assert response.status_code == 201, response.text
        instrument_id = response.json()["id"]
    ticker = ticker or f"E{uuid.uuid4().hex[:6]}".upper()
    response = ws.client.post(
        f"{API}/instruments/{instrument_id}/listings", json={"market": market, "ticker": ticker, "currency": currency}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def draft(ws, account, type_, day="2026-01-05", **fields):
    body = {"account_id": account, "type": type_, "trade_date": day, **fields}
    return ws.client.post(f"{API}/transaction-drafts", json=body)


def confirm(ws, draft_id, **body):
    return ws.client.post(f"{API}/transaction-drafts/{draft_id}/confirm", json=body)


def record(ws, account, type_, day="2026-01-05", **fields):
    created = draft(ws, account, type_, day, **fields)
    assert created.status_code == 201, created.text
    confirmed = confirm(ws, created.json()["id"])
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def position(ws, listing):
    positions = ws.client.get(f"{API}/portfolio").json()["positions"]
    return next((p for p in positions if p["listing_id"] == listing), None)


def audited(ws) -> str:
    """El contenido de la auditoría sin identificadores ni horas, que pueden traer cualquier serie de dígitos."""
    events = ws.client.get(f"{API}/audit-events").json()
    generated = {"id", "actor_id", "target", "occurred_at"}
    return str([{k: v for k, v in event.items() if k not in generated} for event in events])
