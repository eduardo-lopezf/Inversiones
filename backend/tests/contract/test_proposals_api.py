import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.ledger_api import API
from tests.trading_api import Case, ok, usd_listing


def test_responses_match_the_contract(ws):
    case = Case(ws)
    assert_matches(case.preview(), "get", "/order-proposal", 409)
    case.rules()
    assert_matches(case.preview(amount="-1"), "get", "/order-proposal", 422)
    for kind in ("CONTRIBUTION", "REBALANCE"):
        previewed = assert_matches(case.preview(kind), "get", "/order-proposal", 200).json()
        prepared = assert_matches(case.propose(kind), "post", "/order-proposals", 201).json()
        assert prepared["proposal"] == previewed
        assert [o["proposal_kind"] for o in prepared["orders"]] == [kind]
    assert_matches(case.propose(amount="1"), "post", "/order-proposals", 409)
    assert_matches(case.propose(amount=1), "post", "/order-proposals", 422)

    dollars = usd_listing(ws)
    case.rules(currency="USD", targets=[{"listing_id": dollars, "weight": "100"}])
    found = assert_matches(case.preview(mode="practice", amount="100"), "get", "/order-proposal", 200).json()
    assert found["fx"]["rate"] == "18"


@pytest.mark.parametrize(
    ("change", "field"),
    [({"kind": "BUY_ALL"}, "kind"), ({"mode": None}, "mode"), ({"amount": "0"}, "amount"),
     ({"amount": "1.001"}, "amount"), ({"request_id": "corto"}, "request_id"), ({"rationale": "x" * 501}, "rationale"),
     ({"orders": []}, "orders"), ({"limit_price": "1"}, "limit_price")],
)
def test_invalid_requests(ws, change, field):
    case = Case(ws)
    case.rules()
    response = case.propose(**change)
    assert response.status_code == 422 and list(response.json()["fields"]) == [field], response.text


def test_nothing_crosses_between_workspaces(ws, other):
    mine, theirs = Case(ws), Case(other)
    mine.rules()
    theirs.rules()
    for response in (mine.preview(account_id=theirs.account), mine.propose(account_id=theirs.account)):
        assert response.status_code == 422 and list(response.json()["fields"]) == ["account_id"]
    request_id = uuid.uuid4().hex
    first = ok(theirs.propose(request_id=request_id), 201)
    second = ok(mine.propose(request_id=request_id), 201)
    assert first["orders"][0]["id"] != second["orders"][0]["id"]
    assert [o["id"] for o in ok(ws.client.get(f"{API}/orders"))["items"]] == [second["orders"][0]["id"]]
