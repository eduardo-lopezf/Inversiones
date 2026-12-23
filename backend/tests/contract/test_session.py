import pytest
from sqlalchemy import text

from tests.conftest import ORIGIN, PASSWORD, new_client
from tests.contract_schema import assert_matches

URL = "/api/v1/session"


def login(client, email, password=PASSWORD):
    return client.post(URL, json={"email": email, "password": password})


def test_login_sets_a_protected_cookie(ws, anonymous):
    response = assert_matches(login(anonymous, ws.email.upper()), "post", "/session", 204)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert anonymous.get("/api/v1/audit-events").status_code == 200


def test_the_session_token_is_stored_hashed(ws, rows):
    token = ws.client.cookies["session"]
    stored = rows("SELECT token_hash FROM session WHERE workspace_id = :w", w=ws.id)
    assert stored and all(token not in r["token_hash"] for r in stored)


def test_wrong_password_and_unknown_user_look_the_same(ws, anonymous):
    wrong = assert_matches(login(anonymous, ws.email, "otra frase cualquiera"), "post", "/session", 401)
    unknown = assert_matches(login(anonymous, "nadie@example.test"), "post", "/session", 401)
    assert wrong.json() == unknown.json()


def test_logout_revokes_the_session(ws):
    token = ws.client.cookies["session"]
    assert_matches(ws.client.delete(URL), "delete", "/session", 204)
    stolen = new_client()
    stolen.cookies.set("session", token)
    assert stolen.get("/api/v1/audit-events").status_code == 401


def test_an_expired_session_is_rejected(ws, superuser):
    with superuser.begin() as connection:
        connection.execute(text("UPDATE session SET expires_at = now() - interval '1 second' WHERE workspace_id = :w"),
                           {"w": ws.id})
    assert ws.client.get("/api/v1/audit-events").status_code == 401


def test_repeated_failures_are_limited(ws, anonymous):
    for _ in range(5):
        assert login(anonymous, ws.email, "incorrecta del todo").status_code == 401
    blocked = assert_matches(login(anonymous, ws.email), "post", "/session", 429)
    assert blocked.json()["code"] == "too_many_attempts"


@pytest.mark.parametrize("origin", ["https://malicioso.example", "null", None])
def test_writes_require_our_origin(ws, origin):
    del ws.client.headers["Origin"]
    headers = {"Origin": origin} if origin else {}
    response = ws.client.delete(URL, headers=headers)
    assert (response.status_code, response.json()["code"]) == (403, "invalid_origin")
    assert ws.client.get("/api/v1/audit-events").status_code == 200


def test_unknown_hosts_are_rejected(ws):
    assert ws.client.get("/api/v1/audit-events", headers={"Host": "malicioso.example"}).status_code == 400


def test_validation_errors_do_not_echo_the_input(anonymous):
    response = anonymous.post(URL, json={"email": "x@example.test", "password": 12345678})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "12345678" not in response.text and "password" in response.json()["fields"]


def test_anonymous_access_is_rejected(anonymous):
    response = anonymous.get("/api/v1/audit-events")
    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")
    assert anonymous.headers["Origin"] == ORIGIN
