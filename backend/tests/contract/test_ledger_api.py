import csv
import io
import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.ledger_api import API, audited, confirm, create_account, create_listing, draft, position, record


@pytest.fixture
def account(ws):
    return create_account(ws)


@pytest.fixture
def listing(ws):
    return create_listing(ws)


def test_accounts_are_masked(ws, account):
    body = assert_matches(ws.client.get(f"{API}/accounts"), "get", "/accounts", 200).json()
    seen = [(a["alias"], a["masked_number"], a["reconciliation_status"]) for a in body]
    assert seen == [("Bolsa", "••••1234", "never")]


@pytest.mark.parametrize(
    ("change", "field"),
    [({"last4": "12345"}, "last4"), ({"last4": "12a4"}, "last4"), ({"alias": ""}, "alias"),
     ({"institution_code": "NADA"}, "institution_code"), ({"account_number": "123456789"}, "account_number"),
     ({"workspace_id": str(uuid.uuid4())}, "workspace_id")],
)
def test_account_validation(ws, change, field):
    body = {"institution_code": "BANAMEX", "alias": "Bolsa", **change}
    response = assert_matches(ws.client.post(f"{API}/accounts", json=body), "post", "/accounts", 422)
    assert set(response.json()["fields"]) == {field}


def test_one_instrument_can_have_several_listings(ws):
    instrument = ws.client.post(f"{API}/instruments", json={"name": "ETF Mundial", "isin": "US0000000001"})
    assert_matches(instrument, "post", "/instruments", 201)
    create_listing(ws, "MUNDO", instrument_id=instrument.json()["id"])
    create_listing(ws, "MUNDO", "US", "USD", instrument_id=instrument.json()["id"])
    response = ws.client.get(f"{API}/instruments", params={"q": "mundo"})
    found = assert_matches(response, "get", "/instruments", 200).json()
    assert [(x["market"], x["currency"]) for x in found[0]["listings"]] == [("SIC", "MXN"), ("US", "USD")]
    repeated = ws.client.post(f"{API}/instruments/{instrument.json()['id']}/listings",
                              json={"market": "SIC", "ticker": "mundo", "currency": "MXN"})
    assert_matches(repeated, "post", "/instruments/{id}/listings", 409)


def test_search_treats_wildcards_as_text(ws, listing):
    assert ws.client.get(f"{API}/instruments", params={"q": "%"}).json() == []


def test_draft_confirm_and_list(ws, account, listing):
    created = draft(ws, account, "OPENING", listing_id=listing, quantity="10", opening_cost="1000")
    assert_matches(created, "post", "/transaction-drafts", 201)
    confirmed = confirm(ws, created.json()["id"])
    assert_matches(confirmed, "post", "/transaction-drafts/{id}/confirm", 200)
    page = assert_matches(ws.client.get(f"{API}/transactions"), "get", "/transactions", 200).json()
    assert page == {"items": [confirmed.json()], "next_cursor": None}


def test_correction_keeps_and_links_the_original(ws, account, listing):
    original = record(ws, account, "BUY", listing_id=listing, quantity="5", unit_price="120")
    replacement = {"account_id": account, "type": "BUY", "trade_date": "2026-01-05",
                   "listing_id": listing, "quantity": "6", "unit_price": "120"}
    url = f"{API}/transactions/{original['id']}/corrections"
    created = ws.client.post(url, json={"reason": "Eran 6", "replacement": replacement})
    assert_matches(created, "post", "/transactions/{id}/corrections", 201)
    assert not created.json()["possible_duplicates"]
    assert created.json()["effect"]["positions"][0]["quantity_after"] == "6"
    new = confirm(ws, created.json()["id"]).json()
    items = {t["id"]: t for t in ws.client.get(f"{API}/transactions").json()["items"]}
    reversal = items[items[original["id"]]["reversed_by_id"]]
    assert (new["replaces_id"], reversal["reverses_id"]) == (original["id"], original["id"])
    assert (reversal["type"], reversal["note"], len(items)) == ("REVERSAL", "Eran 6", 3)
    assert items[original["id"]]["legs"] == original["legs"]
    assert position(ws, listing)["quantity"] == "6"

    assert_matches(ws.client.post(url, json={"reason": "otra vez"}), "post", "/transactions/{id}/corrections", 409)
    again = ws.client.post(f"{API}/transactions/{reversal['id']}/corrections", json={"reason": "revertir"})
    assert again.json()["code"] == "not_correctable"


def test_reversal_without_replacement(ws, account):
    original = record(ws, account, "DEPOSIT", currency="MXN", amount="10")
    created = ws.client.post(f"{API}/transactions/{original['id']}/corrections", json={"reason": "No existió"})
    assert confirm(ws, created.json()["id"]).json()["type"] == "REVERSAL"
    assert ws.client.get(f"{API}/portfolio").json()["total_mxn"] == "0"


def test_a_correction_cannot_break_later_sales(ws, account, listing):
    original = record(ws, account, "BUY", listing_id=listing, quantity="5", unit_price="120")
    record(ws, account, "SELL", "2026-01-06", listing_id=listing, quantity="5", unit_price="130")
    response = ws.client.post(f"{API}/transactions/{original['id']}/corrections", json={"reason": "No existió"})
    assert response.json()["code"] == "insufficient_position"


def test_two_corrections_of_the_same_movement_cannot_both_win(ws, account):
    original = record(ws, account, "DEPOSIT", currency="MXN", amount="10")
    url = f"{API}/transactions/{original['id']}/corrections"
    first, second = (ws.client.post(url, json={"reason": "No existió"}).json()["id"] for _ in range(2))
    assert confirm(ws, first).status_code == 200
    assert (confirm(ws, second).status_code, confirm(ws, second).json()["code"]) == (409, "already_reversed")


@pytest.fixture
def history(ws, account, listing):
    record(ws, account, "OPENING", "2026-01-01", listing_id=listing, quantity="10", currency="MXN", amount="5000")
    record(ws, account, "BUY", "2026-01-05", listing_id=listing, quantity="1", unit_price="100")
    record(ws, account, "DEPOSIT", "2026-01-06", currency="MXN", amount="10", note='=HYPERLINK("http://x")')
    usd = create_listing(ws, market="US", currency="USD")
    record(ws, account, "OPENING", "2026-01-07", listing_id=usd, quantity="1")


@pytest.mark.parametrize(
    ("filters", "expected"),
    [({}, ["OPENING", "DEPOSIT", "BUY", "OPENING"]), ({"type": "BUY"}, ["BUY"]), ({"market": "US"}, ["OPENING"]),
     ({"from": "2026-01-05", "to": "2026-01-06"}, ["DEPOSIT", "BUY"]), ({"account_id": str(uuid.uuid4())}, []),
     ({"listing_id": "?"}, ["BUY", "OPENING"]), ({"instrument_id": "?"}, ["BUY", "OPENING"])],
)
def test_filters_apply_to_list_and_export(ws, history, listing, filters, expected):
    if filters.get("listing_id"):
        filters = {"listing_id": listing}
    if filters.get("instrument_id"):
        found = ws.client.get(f"{API}/instruments").json()
        filters = {"instrument_id": next(i["id"] for i in found if i["listings"][0]["id"] == listing)}
    items = ws.client.get(f"{API}/transactions", params=filters).json()["items"]
    assert [t["type"] for t in items] == expected
    exported = assert_matches(ws.client.get(f"{API}/transactions/export", params=filters),
                              "get", "/transactions/export", 200)
    ids = [r["movimiento_id"] for r in csv.DictReader(io.StringIO(exported.text.removeprefix("\ufeff")))]
    assert list(dict.fromkeys(ids)) == [t["id"] for t in items]


def test_export_neutralizes_formulas(ws, history):
    text = ws.client.get(f"{API}/transactions/export").text
    notes = {r["nota"] for r in csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))}
    assert "'=HYPERLINK(\"http://x\")" in notes


def test_pages_do_not_repeat_nor_skip(ws, account):
    expected = [record(ws, account, "DEPOSIT", currency="MXN", amount=str(n))["id"] for n in range(1, 6)][::-1]
    seen, cursor = [], None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = ws.client.get(f"{API}/transactions", params=params).json()
        seen += [t["id"] for t in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == expected
    assert ws.client.get(f"{API}/transactions", params={"cursor": "basura"}).status_code == 422


def test_portfolio_without_prices_is_incomplete(ws, history, listing):
    body = assert_matches(ws.client.get(f"{API}/portfolio"), "get", "/portfolio", 200).json()
    assert (body["complete"], body["total_mxn"], body["includes_cash"]) == (False, "4910", True)
    # Un precio por ETF y el tipo de cambio del que cotiza en dólares
    assert len(body["missing"]) == 3
    mine = next(p for p in body["positions"] if p["listing_id"] == listing)
    assert (mine["quantity"], mine["cost"], mine["value"], mine["value_mxn"]) == ("11", None, None, None)
    assert [r["status"] for r in body["reconciliation"]] == ["never"]


def test_portfolio_filters(ws, history):
    market = ws.client.get(f"{API}/portfolio", params={"market": "US"}).json()
    assert (len(market["positions"]), market["cash"], market["includes_cash"]) == (1, [], False)
    past = ws.client.get(f"{API}/portfolio", params={"as_of": "2026-01-04"}).json()
    assert (past["positions"][0]["quantity"], past["cash"][0]["total"]) == ("10", "5000")


def test_dollars_without_a_rate_are_reported_as_missing(ws, account):
    record(ws, account, "DEPOSIT", currency="USD", amount="10")
    body = ws.client.get(f"{API}/portfolio").json()
    assert (body["complete"], body["total_mxn"], body["missing"]) == (False, "0", ["Tipo de cambio MXN por USD"])


def test_nothing_crosses_between_workspaces(ws, other, account, listing):
    movement = record(ws, account, "BUY", listing_id=listing, quantity="5", unit_price="120")
    pending = draft(ws, account, "DEPOSIT", currency="MXN", amount="10").json()["id"]
    assert other.client.get(f"{API}/accounts").json() == []
    assert other.client.get(f"{API}/instruments").json() == []
    assert other.client.get(f"{API}/transactions").json()["items"] == []
    portfolio = other.client.get(f"{API}/portfolio").json()
    assert portfolio["positions"] == portfolio["cash"] == []
    assert movement["id"] not in other.client.get(f"{API}/transactions/export").text
    assert other.client.get(f"{API}/portfolio", params={"account_id": account}).status_code == 404
    assert draft(other, account, "DEPOSIT", currency="MXN", amount="1").status_code == 422
    own = create_account(other)
    assert draft(other, own, "BUY", listing_id=listing, quantity="1", unit_price="1").status_code == 422
    assert confirm(other, pending).status_code == 404
    assert other.client.delete(f"{API}/transaction-drafts/{pending}").status_code == 404
    url = f"{API}/transactions/{movement['id']}/corrections"
    assert other.client.post(url, json={"reason": "ajeno"}).status_code == 404
    instrument = ws.client.get(f"{API}/instruments").json()[0]["id"]
    response = other.client.post(f"{API}/instruments/{instrument}/listings",
                                 json={"market": "BMV", "ticker": "X", "currency": "MXN"})
    assert response.status_code == 404


@pytest.mark.parametrize("path", ["/accounts", "/instruments", "/transactions", "/transactions/export", "/portfolio"])
def test_every_query_requires_a_session(anonymous, path):
    assert anonymous.get(API + path).status_code == 401


def test_recording_and_correcting_are_audited_without_amounts(ws, account):
    movement = record(ws, account, "DEPOSIT", currency="MXN", amount="98765.43", note="privado")
    correction = ws.client.post(f"{API}/transactions/{movement['id']}/corrections", json={"reason": "No existió"})
    confirm(ws, correction.json()["id"])
    response = ws.client.get(f"{API}/audit-events")
    actions = [e["action"] for e in response.json()]
    assert {"account.create", "transaction.confirm", "transaction.correct"} <= set(actions)
    assert "98765" not in audited(ws) and "privado" not in response.text
