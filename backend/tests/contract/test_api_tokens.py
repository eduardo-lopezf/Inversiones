from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.identity.tokens import READABLE
from tests.conftest import new_client
from tests.contract_schema import assert_matches, contract
from tests.contracts_api import bim_account, cede, record_contract
from tests.ledger_api import API, create_account, record

URL = f"{API}/api-tokens"


def body(days=30, name="Claude"):
    return {"name": name, "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat()}


def create(ws, **fields):
    return assert_matches(ws.client.post(URL, json=body(**fields)), "post", "/api-tokens", 201).json()


@pytest.fixture
def claude(ws):
    """Un cliente como el MCP: solo el token, sin cookie ni origen."""
    client = new_client()
    del client.headers["Origin"]
    client.headers["Authorization"] = f"Bearer {create(ws)['token']}"
    return client


def events(ws):
    return [(e["actor_type"], e["action"], e["outcome"]) for e in ws.client.get(f"{API}/audit-events").json()]


def test_the_value_is_shown_once_and_stored_hashed(ws, rows):
    created = create(ws)
    listed = assert_matches(ws.client.get(URL), "get", "/api-tokens", 200)
    assert created["token"].startswith("inv_") and created["token"] not in listed.text
    assert [(t["id"], t["name"], t["scope"], t["last_used_at"]) for t in listed.json()] == [
        (created["id"], "Claude", "read", None)]
    [stored] = rows("SELECT token_hash FROM api_token WHERE id = :i", i=created["id"])
    assert created["token"] not in stored["token_hash"] and len(stored["token_hash"]) == 64


@pytest.mark.parametrize(
    ("change", "field"),
    [({"name": " "}, "name"), ({"name": "x" * 81}, "name"), ({"expires_at": "2020-01-01T00:00:00Z"}, "expires_at"),
     ({"expires_at": body(days=400)["expires_at"]}, "expires_at"),
     ({"expires_at": "2027-01-01T00:00:00"}, "expires_at"),
     ({"scope": "write"}, "scope")],
)
def test_validation(ws, change, field):
    response = ws.client.post(URL, json={**body(), **change})
    assert (response.status_code, set(response.json()["fields"])) == (422, {field})


def test_the_allowed_operations_are_those_of_the_contract():
    declared = {
        path for path, methods in contract()["paths"].items() for method, operation in methods.items()
        if any("apiToken" in s for s in operation.get("security", []) if isinstance(operation, dict))
    }
    assert {f"/api/v1{path}" for path in declared} == set(READABLE)


def test_reads_the_same_as_the_session_and_is_audited(ws, claude):
    record(ws, create_account(ws), "DEPOSIT", amount="100", currency="MXN")
    record_contract(ws, cede(bim_account(ws)))
    for path in READABLE:
        periodic = path.endswith(("/income", "/payment-calendar", "/interest"))
        url = path + ("?from=2026-01-01&to=2026-12-31" if periodic else "")
        response = claude.get(url)
        assert response.status_code == 200, response.text
        assert response.json() == ws.client.get(url).json()
    assert ("api_token", "read.portfolio", "ok") in events(ws)
    assert ws.client.get(URL).json()[0]["last_used_at"]


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/transaction-drafts"), ("POST", "/accounts"), ("POST", "/reconciliations"), ("POST", "/prices"),
     ("POST", "/fx-rates/refresh"), ("POST", "/evidence"), ("POST", "/api-tokens"), ("GET", "/api-tokens"),
     ("POST", "/session"), ("DELETE", "/session"), ("GET", "/audit-events"), ("GET", "/transactions/export"),
     ("POST", "/contract-schedule"), ("POST", "/contract-drafts"), ("GET", "/interest/export"),
     ("POST", "/contract-drafts/00000000-0000-0000-0000-000000000000/confirm"),
     ("POST", "/contracts/00000000-0000-0000-0000-000000000000/terms-drafts"), ("PATCH", "/contracts"),
     ("GET", "/tax-certificates"), ("POST", "/tax-certificates"), ("GET", "/withholding-rates"),
     ("POST", "/withholding-rates"), ("GET", "/prices"),
     ("GET", "/evidence/00000000-0000-0000-0000-000000000000"), ("PATCH", "/portfolio"),
     ("HEAD", "/portfolio"), ("GET", "/portfolio/"), ("GET", "/no-existe")],
)
def test_everything_else_is_denied_and_audited(ws, claude, method, path):
    response = claude.request(method, API + path)
    assert response.status_code == 403
    if method != "HEAD":
        assert response.json()["code"] == "read_only_token"
    assert ("api_token", f"denied.{method.lower()}", "denied") in events(ws)


def test_the_token_wins_over_a_session(ws):
    token = create(ws)["token"]
    response = ws.client.post(f"{API}/accounts", json={}, headers={"Authorization": f"Bearer {token}"})
    assert (response.status_code, response.json()["code"]) == (403, "read_only_token")


def test_revoked(ws, claude):
    token_id = ws.client.get(URL).json()[0]["id"]
    assert_matches(ws.client.delete(f"{URL}/{token_id}"), "delete", "/api-tokens/{id}", 204)
    assert claude.get(f"{API}/portfolio").status_code == 401
    assert ws.client.get(URL).json()[0]["revoked_at"]
    assert ws.client.delete(f"{URL}/{token_id}").status_code == 404


def test_expired(ws, claude, superuser):
    with superuser.begin() as db:
        db.execute(text("UPDATE api_token SET expires_at = now() - interval '1 second' WHERE workspace_id = :w"),
                   {"w": ws.id})
    response = claude.get(f"{API}/portfolio")
    assert (response.status_code, response.json()["code"]) == (401, "invalid_token")


@pytest.mark.parametrize("value", ["Bearer inv_inventado", "Bearer ", "Basic YTpi", "Bearer \xf1"])
def test_unknown_credentials_are_rejected_even_with_a_session(ws, value):
    response = ws.client.get(f"{API}/portfolio", headers={"Authorization": value.encode("latin-1")})
    assert (response.status_code, response.json()["code"]) == (401, "invalid_token")


def test_an_inactive_user_loses_the_token(ws, claude, superuser):
    with superuser.begin() as db:
        db.execute(text('UPDATE "user" SET is_active = false WHERE id = :u'), {"u": ws.user_id})
    assert claude.get(f"{API}/portfolio").status_code == 401


def test_tokens_belong_to_their_workspace(ws, other, claude):
    create_account(other, "Ajena")
    record_contract(other, cede(bim_account(other)))
    assert claude.get(f"{API}/accounts").json() == []
    period = {"from": "2026-01-01", "to": "2026-12-31"}
    assert claude.get(f"{API}/contracts").json() == []
    calendar = claude.get(f"{API}/payment-calendar", params=period).json()
    assert (calendar["overdue"], calendar["items"]) == ([], [])
    assert claude.get(f"{API}/interest", params=period).json()["items"] == []
    token_id = ws.client.get(URL).json()[0]["id"]
    assert other.client.get(URL).json() == []
    assert other.client.delete(f"{URL}/{token_id}").status_code == 404
    assert claude.get(f"{API}/accounts").status_code == 200
