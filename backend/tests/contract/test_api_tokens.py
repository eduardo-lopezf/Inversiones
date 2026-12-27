import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.openapi.utils import get_openapi
from sqlalchemy import text

from app.identity.tokens import PREPARABLE, READABLE
from app.main import app
from tests.conftest import new_client
from tests.contract_schema import assert_matches, contract
from tests.contracts_api import bim_account, cede, record_contract
from tests.ledger_api import API, create_account, record
from tests.trading_api import Case, code_of, ok

URL = f"{API}/api-tokens"


def body(days=30, name="Claude", **more):
    return {**more, "name": name, "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat()}


def create(ws, **fields):
    return assert_matches(ws.client.post(URL, json=body(**fields)), "post", "/api-tokens", 201).json()


def connect(ws, **fields):
    """Un cliente como el MCP: solo el token, sin cookie ni origen."""
    client = new_client()
    del client.headers["Origin"]
    client.headers["Authorization"] = f"Bearer {create(ws, **fields)['token']}"
    return client


@pytest.fixture
def claude(ws):
    return connect(ws)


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
     ({"can_prepare": "sí"}, "can_prepare"), ({"scope": "write"}, "scope")],
)
def test_validation(ws, change, field):
    response = ws.client.post(URL, json={**body(), **change})
    assert (response.status_code, set(response.json()["fields"])) == (422, {field})


def test_the_allowed_operations_are_those_of_the_contract():
    declared = {
        (method, f"{API}{path}")
        for path, methods in contract()["paths"].items() for method, operation in methods.items()
        if isinstance(operation, dict) and any("apiToken" in s for s in operation.get("security", []))
    }
    assert declared == {("get", path) for path in READABLE} | {("post", path) for path in PREPARABLE}


def test_reads_the_same_as_the_session_and_is_audited(ws, claude):
    record(ws, create_account(ws, "Otra"), "DEPOSIT", amount="100", currency="MXN")
    record_contract(ws, cede(bim_account(ws)))
    case = Case(ws)
    case.rules()
    case.buy()
    for path in READABLE:
        periodic = path.endswith(("/income", "/payment-calendar", "/interest"))
        url = path + ("?from=2026-01-01&to=2026-12-31" if periodic else "")
        if path.endswith("/order-proposal"):
            url += f"?account_id={case.account}&kind=CONTRIBUTION&mode=real"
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


# Permiso para preparar órdenes (003, R11)


def preparation(case, **more):
    return {"request_id": uuid.uuid4().hex, "mode": "real", **case.terms(case.a, "BUY", "1", "500"), **more}


def test_tokens_cannot_prepare_unless_the_user_says_so(ws, claude):
    case = Case(ws)
    case.rules()
    assert ws.client.get(URL).json()[0]["can_prepare"] is False
    proposal = {"request_id": uuid.uuid4().hex, "account_id": case.account, "kind": "CONTRIBUTION", "mode": "real"}
    for path, content in (("/orders", preparation(case)), ("/order-proposals", proposal)):
        response = claude.post(API + path, json=content)
        assert (response.status_code, code_of(response)) == (403, "prepare_not_allowed")
    assert events(ws)[:2] == [("api_token", "denied.post", "denied")] * 2
    assert ok(ws.client.get(f"{API}/orders"))["items"] == []


def test_a_token_with_permission_prepares_and_the_user_approves(ws):
    case, preparer = Case(ws), connect(ws, can_prepare=True)
    case.rules()
    body = preparation(case, rationale="Lo pidió el usuario")
    order = assert_matches(preparer.post(f"{API}/orders", json=body), "post", "/orders", 201).json()
    assert (order["status"], order["prepared_by"], order["rationale"]) == (
        "prepared", "api_token", "Lo pidió el usuario")
    assert ok(preparer.post(f"{API}/orders", json=body), 201)["id"] == order["id"]
    proposal = {"request_id": uuid.uuid4().hex, "account_id": case.account, "kind": "CONTRIBUTION", "mode": "real"}
    prepared = ok(preparer.post(f"{API}/order-proposals", json=proposal), 201)
    assert prepared["proposal"] == ok(case.preview()) and prepared["orders"][0]["prepared_by"] == "api_token"
    assert ("api_token", "order.prepare", "ok") in events(ws)
    assert case.approve(order)["status"] == "approved"


def test_its_rejections_are_audited(ws):
    case, preparer = Case(ws), connect(ws, can_prepare=True)
    assert code_of(preparer.post(f"{API}/orders", json=preparation(case, quantity="21"))) == "order_limit"
    ok(case.control("PAUSE"))
    assert code_of(preparer.post(f"{API}/orders", json=preparation(case))) == "trading_paused"
    assert events(ws)[0] == ("api_token", "order.prepare", "denied")


def test_no_other_route_accepts_a_token(ws):
    """Recorre todas las rutas registradas, para que una futura quede cerrada mientras no se decida lo contrario."""
    case, preparer = Case(ws), connect(ws, can_prepare=True)
    order = case.buy()
    allowed = {("GET", p) for p in READABLE} | {("POST", p) for p in PREPARABLE}
    tried = 0
    for path, operations in get_openapi(title="x", version="1", routes=app.routes)["paths"].items():
        if not path.startswith(API):
            continue
        for method in map(str.upper, operations):
            if (method, path) in allowed:
                continue
            url = path.replace("{id}", order["id"] if "/orders/" in path else str(uuid.uuid4()))
            assert "{" not in url
            content = {"terms_id": order["terms_id"], "code": case.phone.code()} if path.endswith("/approve") else {}
            response = preparer.request(method, url, json=content)
            assert (response.status_code, code_of(response)) == (403, "not_allowed"), (method, url)
            tried += 1
    assert tried > 40
    denied = [e for e in ws.client.get(f"{API}/audit-events", params={"limit": 200}).json()
              if e["action"].startswith("denied.")]
    assert len(denied) == tried and {e["actor_type"] for e in denied} == {"api_token"}
    assert case.get(order)["status"] == "prepared"


def test_the_permission_stays_in_its_workspace(ws, other):
    theirs, preparer = Case(other), connect(ws, can_prepare=True)
    mine = Case(ws)
    response = preparer.post(f"{API}/orders", json=preparation(theirs))
    assert response.status_code == 422 and list(response.json()["fields"]) == ["account_id"]
    response = preparer.post(f"{API}/orders", json=preparation(mine, listing_id=theirs.a))
    assert response.status_code == 422 and list(response.json()["fields"]) == ["listing_id"]
    assert ok(other.client.get(f"{API}/orders"))["items"] == []


def test_at_most_twenty_wait_and_the_user_is_not_limited(ws):
    case, preparer = Case(ws), connect(ws, can_prepare=True)
    case.rules()
    made = [ok(preparer.post(f"{API}/orders", json=preparation(case)), 201) for _ in range(20)]
    assert code_of(preparer.post(f"{API}/orders", json=preparation(case))) == "too_many_prepared"
    proposal = {"account_id": case.account, "kind": "CONTRIBUTION", "mode": "real"}
    assert code_of(preparer.post(f"{API}/order-proposals", json={"request_id": uuid.uuid4().hex, **proposal})) == (
        "too_many_prepared")
    case.buy("1")
    ok(case.act(made[0], "close", outcome="cancelled"))
    ok(preparer.post(f"{API}/orders", json=preparation(case)), 201)
