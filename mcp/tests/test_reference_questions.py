"""Claude y el dashboard dan las mismas cifras, contra la API y PostgreSQL reales (FR-017, SC-005, SC-006)."""

import os
import secrets
import socket
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import yaml

from investment_mcp import client
from investment_mcp.server import build
from tests.conftest import call, content

BACKEND = Path(__file__).parents[2] / "backend"
QUESTIONS = yaml.safe_load((Path(__file__).parent / "reference_questions.yaml").read_text())
PASSWORD = "una frase ficticia larga"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    if "DB_PORT" not in os.environ:
        pytest.fail("Falta la base de pruebas. Ejecuta ./scripts/test.sh")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    environment = {**os.environ, "APP_PORT": str(port), "EVIDENCE_DIR": str(tmp_path_factory.mktemp("evidence"))}
    environment.pop("VIRTUAL_ENV", None)
    python = ["uv", "run", "-q", "python", "-m"]

    def create_user():
        email = f"{secrets.token_hex(8)}@example.test"
        subprocess.run([*python, "app.identity.cli", "create-user", "--email", email], cwd=BACKEND, env=environment,
                       input=PASSWORD, text=True, check=True, capture_output=True)
        origin = f"http://127.0.0.1:{port}"
        session = httpx.Client(base_url=f"{origin}/api/v1", headers={"Origin": origin}, timeout=30)
        session.post("/session", json={"email": email, "password": PASSWORD}).raise_for_status()
        expires = (datetime.now(UTC) + timedelta(days=1)).isoformat()
        token = ok(session.post("/api-tokens", json={"name": "Claude", "expires_at": expires}))["token"]
        return session, token

    server = subprocess.Popen(
        [str(BACKEND / ".venv/bin/python"), "-m", "uvicorn", "app.main:app", "--port", str(port), "--no-access-log"],
        cwd=BACKEND, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/healthz").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            pytest.fail("La API no inició")
        yield port, create_user(), create_user()
    finally:
        server.terminate()
        server.wait(timeout=10)


def ok(response):
    assert response.is_success, response.text
    return response.json()


@pytest.fixture(scope="module")
def portfolio(api):
    """Los dos casos de quickstart.md en una sola cuenta, conciliada."""
    _, (session, _), _ = api
    post = lambda path, **body: ok(session.post(path, json=body))
    account = post("/accounts", institution_code="BANAMEX", alias="Bolsa", last4="1234")["id"]
    instrument = post("/instruments", name="ETF Referencia")["id"]
    sic, us = (
        post(f"/instruments/{instrument}/listings", market=m, ticker="REF", currency=c)["id"]
        for m, c in (("SIC", "MXN"), ("US", "USD"))
    )

    def record(type_, day, **fields):
        draft = post("/transaction-drafts", account_id=account, type=type_, trade_date=day, **fields)
        post(f"/transaction-drafts/{draft['id']}/confirm")

    record("OPENING", "2026-01-02", listing_id=sic, quantity="10", opening_cost="1000", currency="MXN", amount="5000")
    record("DEPOSIT", "2026-01-02", currency="USD", amount="200")
    record("BUY", "2026-01-05", listing_id=sic, quantity="5", unit_price="120", fee="1.50", vat="0.24")
    record("BUY", "2026-01-05", listing_id=us, quantity="2", unit_price="100", fx_to_base="18", fx_date="2026-01-05",
           fx_source="Prueba")
    record("SELL", "2026-01-06", listing_id=sic, quantity="3", unit_price="130", fee="1", vat="0.16")
    record("DIVIDEND", "2026-01-07", listing_id=sic, currency="MXN", amount="20", withholding="2")
    record("SPLIT", "2026-01-08", listing_id=sic, split_from="1", split_to="2")
    record("DEPOSIT", "2026-01-09", currency="MXN", amount="1000")
    for listing, value in ((sic, "60"), (us, "110")):
        post("/prices", listing_id=listing, price_date="2026-01-09", value=value, source="Bancanet")
    post("/fx-rates", rate_date="2026-01-09", rate="17.5", source="Manual")
    post("/reconciliations", account_id=account, as_of="2026-01-09", cash=[{"currency": "MXN", "total": "5805.10"}],
         securities=[{"listing_id": sic, "quantity": "24"}, {"listing_id": us, "quantity": "2"}])


@pytest.fixture
def ask(api, monkeypatch):
    port, owner, stranger = api
    monkeypatch.setenv("APP_PORT", str(port))

    def ask(question, user=owner):
        monkeypatch.setattr(client, "read_token", lambda: user[1])
        return content(call(build(), question["tool"], **question["arguments"]))

    ask.owner, ask.stranger = owner, stranger
    return ask


def dig(value, path):
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def test_there_are_ten_questions():
    assert len(QUESTIONS) == 10


@pytest.mark.parametrize("question", QUESTIONS, ids=[q["question"] for q in QUESTIONS])
def test_claude_and_the_dashboard_agree(portfolio, ask, question):
    answer = dig(ask(question)["data"], question["value"])
    screen = question["dashboard"]
    shown = dig(ok(ask.owner[0].get(screen["path"], params=screen["params"])), screen["value"])
    assert answer == shown == question["expected"]


def test_another_workspace_sees_nothing_of_it(portfolio, ask):
    for question in QUESTIONS:
        data = ask(question, ask.stranger)["data"]
        assert "REF" not in str(data) and "Bolsa" not in str(data)


def test_writing_with_the_token_is_denied_and_audited(portfolio, api):
    port, (session, token), _ = api
    before = ok(session.get("/transactions"))
    response = httpx.post(f"http://127.0.0.1:{port}/api/v1/transaction-drafts", json={},
                          headers={"Authorization": f"Bearer {token}"})
    assert (response.status_code, response.json()["code"]) == (403, "read_only_token")
    assert ok(session.get("/transactions")) == before
    assert "denied.post" in {e["action"] for e in ok(session.get("/audit-events"))}
