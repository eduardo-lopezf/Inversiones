import asyncio
import sys
from pathlib import Path

import httpx
import pytest
from mcp import Client, StdioServerParameters

from investment_mcp import client
from investment_mcp.server import build
from tests.conftest import TOKEN, FakeApi, content

pytestmark = pytest.mark.usefixtures("token")
ACCOUNT = {"id": "a", "alias": "Bolsa", "masked_number": "••••1234", "reconciliation_status": "balanced"}
QUOTE = {"value": "1", "date": "2026-01-01", "source": "Bancanet", "stale": False}
PORTFOLIO = {"as_of": "2026-01-09", "complete": True, "missing": [], "includes_cash": True, "positions": [],
             "fx": None, "contracts": [], "reconciliation": [{"status": "balanced"}], "total_mxn": "10.10"}
WRITING = {"prepare_order", "prepare_order_proposal"}
ID = "00000000-0000-0000-0000-000000000001"


def test_exactly_these_tools_over_stdio():
    parameters = StdioServerParameters(
        command=sys.executable, args=["-m", "investment_mcp.server"], cwd=str(Path(__file__).parents[1])
    )

    async def tools():
        async with Client(parameters) as session:
            return (await session.list_tools()).tools

    found = asyncio.run(tools())
    assert {t.name for t in found} == {
        "get_portfolio", "list_accounts", "list_transactions", "get_income", "get_reconciliation_status",
        "find_instrument", "list_contracts", "get_payment_calendar", "get_interest", "get_trading_settings", "list_orders",
        "preview_order_proposal", *WRITING}
    for tool in found:
        assert tool.annotations.read_only_hint is (tool.name not in WRITING) and tool.annotations.destructive_hint is False
        assert "no confiable" in tool.description
        parameters = set(tool.input_schema.get("properties", {}))
        assert not parameters & {"workspace_id", "workspace", "url", "base_url", "token", "user_id"}


def test_portfolio_passes_parameters_and_figures_untouched():
    api = FakeApi(portfolio=PORTFOLIO)
    result = content(api.call("get_portfolio", as_of="2026-01-09", account_id=ID, market="SIC"))
    assert result == {"data": PORTFOLIO, "as_of": "2026-01-09", "warnings": []}
    [request] = api.requests
    assert (request.method, request.url.host) == ("GET", "127.0.0.1")
    assert dict(request.url.params) == {"as_of": "2026-01-09", "account_id": ID, "market": "SIC"}
    assert request.headers["authorization"] == f"Bearer {TOKEN}"


def test_portfolio_warnings():
    position = {"quantity": "2", "price": {**QUOTE, "stale": True}}
    data = {**PORTFOLIO, "complete": False, "missing": ["Precio de X (SIC)"], "includes_cash": False,
            "positions": [position, {"quantity": "0", "price": position["price"]}, {"quantity": "1", "price": None}],
            "fx": {**QUOTE, "stale": True},
            "reconciliation": [{"status": s} for s in ("never", "never", "differences", "needs_review", "balanced")]}
    warnings = content(FakeApi(portfolio=data).call("get_portfolio"))["warnings"]
    assert len(warnings) == 7
    assert "falta(n) 1 dato(s)" in warnings[0] and warnings[1].startswith("1 precio(s)")
    assert "tipo de cambio" in warnings[2] and "no incluye efectivo ni renta fija" in warnings[3]
    assert warnings[4].startswith("2 cuenta(s) nunca")
    assert "la institución" in warnings[4] and "Bancanet" not in str(warnings)


def test_transactions_map_the_period_and_hide_evidence():
    page = {"items": [{"id": "t", "note": "x", "evidence_ids": ["secreta"]}], "next_cursor": "sigue"}
    api = FakeApi(transactions=page, accounts=[{**ACCOUNT, "reconciliation_status": "never"}])
    result = content(api.call("list_transactions", date_from="2026-01-01", date_to="2026-01-31", type="BUY", limit=200))
    assert result["data"] == {"items": [{"id": "t", "note": "x"}], "next_cursor": "sigue"}
    assert result["as_of"] == "2026-01-31" and len(result["warnings"]) == 1
    assert dict(api.requests[0].url.params) == {
        "from": "2026-01-01", "to": "2026-01-31", "type": "BUY", "limit": "200"}


def test_income():
    api = FakeApi(income={"from": "2026-01-01", "to": "2026-01-31", "items": [], "totals": []}, accounts=[ACCOUNT])
    assert content(api.call("get_income", date_from="2026-01-01", date_to="2026-01-31"))["as_of"] == "2026-01-31"


def test_reconciliation_status_covers_accounts_never_reconciled():
    accounts = [ACCOUNT, {**ACCOUNT, "id": "b", "alias": "Otra", "reconciliation_status": "never"}]
    recent = {"account_id": "a", "as_of": "2026-02-01", "evidence_id": "secreta", "items": []}
    api = FakeApi(accounts=accounts, reconciliations=[recent, {**recent, "as_of": "2026-01-01"}])
    result = content(api.call("get_reconciliation_status"))
    assert [(a["alias"], a["status"], (a["latest"] or {}).get("as_of")) for a in result["data"]] == [
        ("Bolsa", "balanced", "2026-02-01"), ("Otra", "never", None)]
    assert "secreta" not in str(result) and len(result["warnings"]) == 1


def test_accounts_stay_masked_and_instruments_are_searched():
    api = FakeApi(accounts=[ACCOUNT], instruments=[])
    assert content(api.call("list_accounts"))["data"][0]["masked_number"] == "••••1234"
    content(api.call("find_instrument", q="demo & más"))
    assert api.requests[-1].url.params["q"] == "demo & más"


@pytest.mark.parametrize(
    ("reply", "expected"),
    [(httpx.ConnectError("x"), "no responde"), (httpx.ReadTimeout("x"), "no responde"),
     (httpx.Response(401, json={}), "ya no es válido"), (httpx.Response(403, json={}), "no permite esta consulta"),
     (httpx.Response(422, json={"fields": {"to": "Fecha inválida"}}), "to: Fecha inválida"),
     (httpx.Response(302, headers={"location": "https://malicioso.example"}), "error (302)"),
     (httpx.Response(500, text="detalle interno"), "error (500)")],
)
def test_errors_tell_claude_what_to_do(reply, expected):
    api = FakeApi(portfolio=reply)
    result = api.call("get_portfolio")
    text = result.content[0].text
    assert result.is_error and expected in text
    assert TOKEN not in text and "interno" not in text and len(api.requests) == 1


def test_missing_token_sends_nothing(monkeypatch):
    monkeypatch.setattr(client, "read_token", lambda: None)
    api = FakeApi()
    result = api.call("list_accounts")
    assert result.is_error and "mcp-token.sh" in result.content[0].text and api.requests == []


@pytest.mark.parametrize("arguments", [{"limit": 201}, {"type": "APPROVE"}, {"date_from": "ayer"}])
def test_invalid_parameters_never_reach_the_api(arguments):
    api = FakeApi()
    assert api.call("list_transactions", **arguments).is_error and api.requests == []


def test_the_client_can_only_read_and_prepare():
    public = {name for name in dir(client.Client) if not name.startswith("_")}
    assert public == {"get", "prepare"} and client.PREPARABLE == {"/orders", "/order-proposals"}
    assert build().name == "investment-portfolio"
