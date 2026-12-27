"""Claude y el dashboard dan las mismas cifras, contra la API y PostgreSQL reales (FR-017, SC-005 y SC-006 de 001; historia 4
de 002; historia 5 de 003)."""

import base64
import hashlib
import hmac
import os
import secrets
import socket
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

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
        token = ok(session.post("/api-tokens", json={"name": "Claude", "expires_at": expires, "can_prepare": True}))["token"]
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
        yield port, create_user(), create_user(), create_user()
    finally:
        server.terminate()
        server.wait(timeout=10)


def ok(response):
    assert response.is_success, response.text
    return response.json()


@pytest.fixture(scope="module")
def portfolio(api):
    """Los dos casos de quickstart.md en una sola cuenta, conciliada."""
    _, (session, _), _, _ = api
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
    # Posterior a las fechas de Banamex, para no cambiar sus cifras
    bim = post("/accounts", institution_code="BIM", alias="Plazo BIM", last4="4321")["id"]
    deposit = post("/transaction-drafts", account_id=bim, type="DEPOSIT", trade_date="2026-01-15", currency="MXN",
                   amount="250000")
    post(f"/transaction-drafts/{deposit['id']}/confirm")

    def contract(product, principal, rate, dates, *payments):
        draft = post("/contract-drafts", account_id=bim, product=product, alias=f"{product} enero", currency="MXN",
                     principal=principal, payments=list(payments),
                     terms={"annual_rate": rate, "start_date": "2026-01-15", "payment_dates": dates})
        post(f"/contract-drafts/{draft['id']}/confirm")

    def paid(type_, day, interest, withholding, **more):
        return {"type": type_, "trade_date": day, "scheduled_date": day, "interest": interest,
                "withholding": withholding, **more}

    contract("PRLV", "100000", "0.10", ["2026-04-16"],
             paid("REDEMPTION", "2026-04-16", "2527.78", "224.38", principal="100000"))
    contract("CEDE", "120000", "0.09", [f"2026-{m:02}-15" for m in range(2, 13)] + ["2027-01-15"],
             paid("INTEREST", "2026-02-15", "930", "91.73"), paid("INTEREST", "2026-03-15", "840", "82.85"),
             paid("INTEREST", "2026-04-15", "930", "91.73"))
    post("/reconciliations", account_id=account, as_of="2026-01-09", cash=[{"currency": "MXN", "total": "5805.10"}],
         securities=[{"listing_id": sic, "quantity": "24"}, {"listing_id": us, "quantity": "2"}])


def code(key, offset):
    """Código de 6 dígitos (RFC 6238). Cada uno sirve una vez y se acepta el anterior, el actual y el siguiente."""
    digest = hmac.digest(key, (int(time.time()) // 30 + offset).to_bytes(8, "big"), hashlib.sha1)
    start = digest[-1] & 15
    return str((int.from_bytes(digest[start:start + 4], "big") & 0x7FFFFFFF) % 10**6).zfill(6)


@pytest.fixture(scope="module")
def trading(api):
    """El caso de quickstart.md de 003, en otro espacio para no cambiar las cifras de los demás. Devuelve la cuenta."""
    port, _, _, (session, token) = api
    post = lambda path, **body: ok(session.post(path, json=body))
    today = datetime.now(ZoneInfo("America/Mexico_City")).date().isoformat()
    account = post("/accounts", institution_code="BANAMEX", alias="Bolsa", last4="1234")["id"]

    def opening(**fields):
        draft = post("/transaction-drafts", account_id=account, type="OPENING", trade_date="2026-01-02", **fields)
        post(f"/transaction-drafts/{draft['id']}/confirm")

    opening(currency="MXN", amount="10000")
    listings = []
    for ticker, quantity, cost, value in (("AAA", "100", "45000", "500"), ("BBB", "200", "40000", "250")):
        instrument = post("/instruments", name=f"ETF {ticker}")["id"]
        listing = post(f"/instruments/{instrument}/listings", market="SIC", ticker=ticker, currency="MXN")["id"]
        opening(listing_id=listing, quantity=quantity, opening_cost=cost)
        post("/prices", listing_id=listing, price_date=today, value=value, source="Bancanet")
        listings.append(listing)
    secret = post("/second-factor", password=PASSWORD)["secret"]
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    post("/second-factor/confirm", code=code(key, 0))
    post("/trading-limits", max_order_mxn="10000", max_month_mxn="15000", max_price_age_days=1, listing_ids=listings,
         code=code(key, 1))
    post("/trading-fees", account_id=account, commission_rate="0.0025", vat_rate="0.16")
    post("/investment-rules", account_id=account, currency="MXN", tolerance="5", allow_sells=True,
         contribution_amount="10000", contribution_days=[],
         targets=[{"listing_id": listings[0], "weight": "60"}, {"listing_id": listings[1], "weight": "40"}])
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("APP_PORT", str(port))
        patch.setattr(client, "read_token", lambda: token)
        made = content(call(
            build(), "prepare_order", request_id="pregunta-de-referencia", mode="practice", account_id=account,
            listing_id=listings[0], side="BUY", quantity="10", limit_price="500", rationale="Referencia",
        ))
    assert made["data"]["prepared_by"] == "api_token" and made["data"]["status"] == "prepared"
    return account


@pytest.fixture
def ask(api, trading, monkeypatch):
    port, owner, stranger, trader = api
    monkeypatch.setenv("APP_PORT", str(port))

    def user_of(question):
        return trader if question.get("feature") == "órdenes" else owner

    def complete(values):
        """La cuenta solo se conoce al crearla."""
        return {k: trading if v == "ACCOUNT" else v for k, v in values.items()}

    def raw(question, user=None):
        monkeypatch.setattr(client, "read_token", lambda: (user or user_of(question))[1])
        return call(build(), question["tool"], **complete(question["arguments"]))

    def ask(question):
        return content(raw(question))

    ask.raw, ask.user_of, ask.complete, ask.stranger = raw, user_of, complete, stranger
    return ask


def dig(value, path):
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def test_there_are_ten_questions_of_each_feature():
    fixed_income = [q for q in QUESTIONS if q.get("feature") == "BIM"]
    orders = [q for q in QUESTIONS if q.get("feature") == "órdenes"]
    assert (len(QUESTIONS), len(fixed_income), len(orders)) == (30, 10, 10)


@pytest.mark.parametrize("question", QUESTIONS, ids=[q["question"] for q in QUESTIONS])
def test_claude_and_the_dashboard_agree(portfolio, ask, question):
    answer = dig(ask(question)["data"], question["value"])
    screen = question["dashboard"]
    session = ask.user_of(question)[0]
    shown = dig(ok(session.get(screen["path"], params=ask.complete(screen["params"]))), screen["value"])
    assert answer == shown == question["expected"]


def test_another_workspace_sees_nothing_of_it(portfolio, ask):
    for question in QUESTIONS:
        result = ask.raw(question, ask.stranger)
        # Una cuenta ajena no existe
        assert result.is_error == (question["tool"] == "preview_order_proposal")
        assert not any(name in str(result.content) for name in ("REF", "Bolsa", "BIM", "PRLV", "CEDE", "AAA", "BBB"))


def test_overdue_payments_are_announced(portfolio, ask):
    question = next(q for q in QUESTIONS if q["tool"] == "get_payment_calendar")
    assert "vencido(s) sin registrar" in ask(question)["warnings"][0]


@pytest.mark.parametrize("path", ["/transaction-drafts", "/contract-drafts", "/trading-control", "/trading-limits"])
def test_writing_with_the_token_is_denied_and_audited(portfolio, api, path):
    port, (session, token), _, _ = api
    before = ok(session.get("/transactions"))
    response = httpx.post(f"http://127.0.0.1:{port}/api/v1{path}", json={},
                          headers={"Authorization": f"Bearer {token}"})
    assert (response.status_code, response.json()["code"]) == (403, "not_allowed")
    assert ok(session.get("/transactions")) == before
    assert "denied.post" in {e["action"] for e in ok(session.get("/audit-events"))}
