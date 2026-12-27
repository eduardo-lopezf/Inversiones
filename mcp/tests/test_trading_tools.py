import asyncio
import json

import httpx
import pytest
from mcp import Client

from investment_mcp.server import INSTRUCTIONS, build
from tests.conftest import FakeApi, content

pytestmark = pytest.mark.usefixtures("token")
ID = "00000000-0000-0000-0000-000000000001"
ORDER = {"id": "o", "mode": "real", "status": "prepared", "needs_confirmation": False, "deviations": []}
PROPOSAL = {"as_of": "2026-01-09", "mode": "real", "orders": [{"quantity": "19"}], "next_buys": [], "notes": []}
SETTINGS = {"paused": False, "real_enabled": True, "contributions_due": []}
PREPARE = {"request_id": "peticion-1", "mode": "real", "account_id": ID, "listing_id": ID, "side": "BUY",
           "quantity": "19", "limit_price": "500.00", "rationale": "Aportación"}
PROPOSE = {"request_id": "peticion-1", "mode": "real", "account_id": ID, "kind": "CONTRIBUTION", "rationale": "x"}


@pytest.fixture(scope="module")
def tools():
    async def listed():
        async with Client(build()) as session:
            return (await session.list_tools()).tools

    return {t.name: t for t in asyncio.run(listed())}


def test_the_two_that_write_say_so_and_say_what_they_do_not_do(tools):
    for name in ("prepare_order", "prepare_order_proposal"):
        hints = tools[name].annotations
        assert (hints.read_only_hint, hints.destructive_hint, hints.idempotent_hint) == (False, False, True)
        assert "autoriza" in tools[name].description and "dashboard" in tools[name].description
        assert {"request_id", "mode", "rationale"} <= set(tools[name].input_schema["required"])
    assert "mode" in tools["preview_order_proposal"].input_schema["required"]


def test_nothing_approves_or_controls(tools):
    verbs = ("approve", "capture", "close", "fill", "limit", "pause", "resume", "rules", "token", "factor", "submit")
    assert [name for name in tools if any(verb in name for verb in verbs)] == []
    fields = {f for t in tools.values() for f in t.input_schema.get("properties", {})}
    assert not fields & {"code", "password", "terms_id", "recovery_code"}


def test_the_server_no_longer_claims_to_be_read_only():
    assert "solo lectura" not in INSTRUCTIONS
    for text in ("Nunca las aprueba", "confirma en la conversación", "No elijas ETF"):
        assert text in INSTRUCTIONS


def test_an_order_is_sent_exactly_as_given():
    api = FakeApi(orders=httpx.Response(201, json=ORDER))
    result = content(api.call("prepare_order", **PREPARE, valid_until="2026-01-30"))
    assert result["data"] == ORDER and "aprobación del usuario" in result["warnings"][0]
    [request] = api.requests
    assert (request.method, request.url.path) == ("POST", "/api/v1/orders")
    assert json.loads(request.content) == {**PREPARE, "valid_until": "2026-01-30"}


def test_a_proposal():
    api = FakeApi(**{"order-proposal": PROPOSAL, "order-proposals": httpx.Response(
        201, json={"proposal": PROPOSAL, "orders": [ORDER]})})
    seen = content(api.call("preview_order_proposal", account_id=ID, kind="CONTRIBUTION", mode="real", amount="10000"))
    assert (seen["data"], seen["as_of"], len(seen["warnings"])) == (PROPOSAL, "2026-01-09", 1)
    assert dict(api.requests[0].url.params) == {
        "account_id": ID, "kind": "CONTRIBUTION", "mode": "real", "amount": "10000"}
    made = content(api.call("prepare_order_proposal", **PROPOSE))
    assert made["data"]["proposal"] == PROPOSAL and json.loads(api.requests[1].content) == PROPOSE


def test_practice_is_always_announced():
    practice = {**ORDER, "mode": "practice"}
    page = {"items": [practice, ORDER], "next_cursor": None}
    listed = content(FakeApi(orders=page).call("list_orders", mode="practice", status="prepared"))
    assert listed["warnings"][0].startswith("1 orden(es) es/son de práctica")
    made = content(FakeApi(orders=httpx.Response(201, json=practice)).call("prepare_order", **PREPARE))
    assert "práctica" in made["warnings"][0]
    proposal = {**PROPOSAL, "mode": "practice"}
    seen = FakeApi(**{"order-proposal": proposal}).call(
        "preview_order_proposal", account_id=ID, kind="REBALANCE", mode="practice")
    assert "ficticio" in content(seen)["warnings"][1]


def test_settings_warn_about_the_pause_and_what_is_due():
    assert content(FakeApi(**{"trading-settings": SETTINGS}).call("get_trading_settings"))["warnings"] == []
    stopped = {"paused": True, "real_enabled": False, "contributions_due": [{}]}
    warnings = content(FakeApi(**{"trading-settings": stopped}).call("get_trading_settings"))["warnings"]
    assert len(warnings) == 3 and "paro" in warnings[0]


@pytest.mark.parametrize("missing", ["mode", "request_id", "rationale"])
def test_nothing_is_assumed(missing):
    api = FakeApi()
    assert api.call("prepare_order", **{k: v for k, v in PREPARE.items() if k != missing}).is_error
    assert api.call("prepare_order_proposal", **{k: v for k, v in PROPOSE.items() if k != missing}).is_error
    assert api.requests == []


@pytest.mark.parametrize(
    ("reply", "expected"),
    [(httpx.Response(403, json={}), "Solo el usuario puede darlo"),
     (httpx.ConnectError("x"), "no responde"), (httpx.ReadTimeout("x"), "mismo request_id"),
     (httpx.Response(409, json={"title": "El paro está activo"}), "El paro está activo."),
     (httpx.Response(422, json={"title": "Rebasa", "detail": "Quedan 5."}), "Rebasa. Quedan 5."),
     (httpx.Response(422, json={"title": "Revisa", "fields": {"quantity": "Entera"}}), "quantity: Entera")],
)
def test_rejections_are_explained(reply, expected):
    api = FakeApi(orders=reply)
    result = api.call("prepare_order", **PREPARE)
    assert result.is_error and expected in result.content[0].text and len(api.requests) == 1
