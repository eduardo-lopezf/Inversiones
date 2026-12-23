"""Atajos para precios y tipos de cambio a través de la API."""

from tests.ledger_api import API


def price(ws, listing, day, value, source="Bancanet"):
    body = {"listing_id": listing, "price_date": day, "value": value, "source": source}
    return ws.client.post(f"{API}/prices", json=body)


def rate(ws, day, value, source="Manual"):
    return ws.client.post(f"{API}/fx-rates", json={"rate_date": day, "rate": value, "source": source})


def portfolio(ws, **params):
    response = ws.client.get(f"{API}/portfolio", params=params)
    assert response.status_code == 200, response.text
    return response.json()
