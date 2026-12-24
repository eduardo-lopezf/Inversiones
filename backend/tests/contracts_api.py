"""Atajos para contratos de renta fija a través de la API, con el caso de quickstart.md de 002."""

from tests.ledger_api import API, record

ISR_2026 = "0.009"


def bim_account(ws, alias="BIM", deposit="250000"):
    response = ws.client.post(f"{API}/accounts", json={"institution_code": "BIM", "alias": alias, "last4": "4321"})
    assert response.status_code == 201, response.text
    account = response.json()["id"]
    if deposit:
        record(ws, account, "DEPOSIT", "2026-01-15", currency="MXN", amount=deposit)
    return account


def interest(day, gross, withholding, scheduled=None):
    return {"type": "INTEREST", "trade_date": day, "scheduled_date": scheduled or day, "interest": gross,
            "withholding": withholding}


PRLV_PAID = {"type": "REDEMPTION", "trade_date": "2026-04-16", "scheduled_date": "2026-04-16", "principal": "100000",
             "interest": "2527.78", "withholding": "224.38"}
CEDE_PAID = [interest("2026-02-15", "930", "91.73"), interest("2026-03-15", "840", "82.85"),
             interest("2026-04-15", "930", "91.73")]


def prlv(account, payments=(PRLV_PAID,), **more):
    terms = {"annual_rate": "0.10", "start_date": "2026-01-15", "payment_dates": ["2026-04-16"]} | more.pop("terms", {})
    return {"account_id": account, "product": "PRLV", "alias": "PRLV enero", "currency": "MXN", "principal": "100000",
            "terms": terms, "payments": list(payments), **more}


def cede(account, payments=CEDE_PAID, **more):
    dates = [f"2026-{month:02}-15" for month in range(2, 13)] + ["2027-01-15"]
    terms = {"annual_rate": "0.09", "start_date": "2026-01-15", "payment_dates": dates} | more.pop("terms", {})
    return {"account_id": account, "product": "CEDE", "alias": "CEDE enero", "currency": "MXN", "principal": "120000",
            "terms": terms, "payments": list(payments), **more}


def draft_contract(ws, body):
    return ws.client.post(f"{API}/contract-drafts", json=body)


def confirm_contract(ws, draft_id, **body):
    return ws.client.post(f"{API}/contract-drafts/{draft_id}/confirm", json=body)


def draft_terms(ws, contract, **changes):
    """Propone las condiciones actuales con los cambios indicados."""
    top = {k: changes.pop(k) for k in ("alias", "last4", "reason") if k in changes}
    body = {"alias": contract["alias"], "reason": "Error de captura", "terms": contract["terms"] | changes, **top}
    return ws.client.post(f"{API}/contracts/{contract['id']}/terms-drafts", json=body)


def settle(ws, created):
    assert created.status_code == 201, created.text
    confirmed = confirm_contract(ws, created.json()["id"])
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def record_contract(ws, body):
    return settle(ws, draft_contract(ws, body))


def contracts(ws, **params):
    response = ws.client.get(f"{API}/contracts", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def one(ws, contract_id, **params):
    return next(c for c in contracts(ws, **params) if c["id"] == contract_id)


def get(ws, path, **params):
    """`start` y `end` son el periodo."""
    names = {"start": "from", "end": "to"}
    response = ws.client.get(f"{API}{path}", params={names.get(k, k): v for k, v in params.items()})
    assert response.status_code == 200, response.text
    return response.json()


def certificate(ws, account, year=2026, interest="5227.78", withholding="500", **more):
    body = {"account_id": account, "year": year, "currency": "MXN", "nominal_interest": interest,
            "withholding": withholding, **more}
    return ws.client.post(f"{API}/tax-certificates", json=body)


def payments_of(ws, contract_id, type_=None):
    items = ws.client.get(f"{API}/transactions", params={"contract_id": contract_id, "limit": 200}).json()["items"]
    return [t for t in items if not t["reversed_by_id"] and t["type"] == (type_ or t["type"]) != "REVERSAL"]
