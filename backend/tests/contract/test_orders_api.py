import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.ledger_api import API
from tests.trading_api import Case, day, ok, post

ONE = "/orders/{id}"
ACTIONS = ("terms", "approve", "capture", "close", "practice-fills")


def test_responses_match_the_contract(ws):
    case = Case(ws)
    assert_matches(case.prepare(quantity="1.5"), "post", "/orders", 422)
    assert_matches(case.prepare(quantity="1000"), "post", "/orders", 422)
    order = assert_matches(case.prepare(rationale="Texto"), "post", "/orders", 201).json()
    path = f"{API}/orders/{order['id']}"
    terms = case.terms(case.a, "BUY", "10", "500")
    order = assert_matches(ws.client.post(f"{path}/terms", json=terms), "post", f"{ONE}/terms", 200).json()
    wrong = {"terms_id": str(uuid.uuid4())}
    assert_matches(case.act(order, "capture", **wrong), "post", f"{ONE}/capture", 409)
    assert_matches(case.try_approve(order, case.phone.wrong()), "post", f"{ONE}/approve", 422)
    assert_matches(case.try_approve(order), "post", f"{ONE}/approve", 200)
    assert_matches(case.act(order, "capture", terms_id=order["terms_id"]), "post", f"{ONE}/capture", 200)
    assert_matches(case.act(order, "practice-fills", quantity="1", price="1"), "post", f"{ONE}/practice-fills", 409)
    assert_matches(case.act(order, "close", outcome="rejected"), "post", f"{ONE}/close", 200)
    assert_matches(case.act(order, "close", outcome="expired"), "post", f"{ONE}/close", 409)
    detail = assert_matches(ws.client.get(path), "get", ONE, 200).json()
    assert [h["kind"] for h in detail["history"]] == ["PREPARED", "TERMS", "APPROVED", "CAPTURED", "CLOSED"]
    listed = assert_matches(ws.client.get(f"{API}/orders"), "get", "/orders", 200).json()["items"]
    assert listed == [{k: v for k, v in detail.items() if k != "history"}]

    practice = ok(case.prepare(mode="practice"), 201)
    case.capture(case.approve(practice))
    filled = case.act(practice, "practice-fills", quantity="19", price="500")
    assert_matches(filled, "post", f"{ONE}/practice-fills", 200)


def test_no_action_reaches_another_workspace(ws, other):
    mine, theirs = Case(ws), Case(other)
    order = theirs.buy()
    bodies = {
        "terms": mine.terms(mine.a, "BUY", "1", "500"),
        "approve": {"terms_id": order["terms_id"], "code": mine.phone.code()},
        "capture": {"terms_id": order["terms_id"]}, "close": {"outcome": "cancelled"},
        "practice-fills": {"quantity": "1", "price": "500"},
    }
    assert set(bodies) == set(ACTIONS)
    for action, body in bodies.items():
        assert_matches(mine.act(order, action, **body), "post", f"{ONE}/{action}", 404)
    assert_matches(ws.client.get(f"{API}/orders/{order['id']}"), "get", ONE, 404)
    assert ok(ws.client.get(f"{API}/orders"))["items"] == []
    assert ws.client.get(f"{API}/orders", params={"cursor": order["id"]}).status_code == 422
    for field, value in (("account_id", theirs.account), ("listing_id", theirs.a)):
        response = mine.prepare(**{field: value}) if field == "account_id" else mine.prepare(value)
        assert response.status_code == 422 and list(response.json()["fields"]) == [field]
    assert theirs.get(order)["status"] == "prepared"


@pytest.mark.parametrize(
    ("change", "field"),
    [({"quantity": "0"}, "quantity"), ({"quantity": "-1"}, "quantity"), ({"quantity": 1}, "quantity"),
     ({"limit_price": "0"}, "limit_price"), ({"limit_price": "1.00001"}, "limit_price"),
     ({"limit_price": None}, "limit_price"), ({"side": "SHORT"}, "side"), ({"mode": "paper"}, "mode"),
     ({"request_id": "corto"}, "request_id"), ({"rationale": "x" * 501}, "rationale"),
     ({"order_type": "market"}, "order_type"), ({"valid_until": day(-1)}, "valid_until"),
     ({"valid_until": day(31)}, "valid_until")],
)
def test_invalid_orders(ws, change, field):
    response = Case(ws).prepare(**change)
    assert response.status_code == 422 and list(response.json()["fields"]) == [field], response.text


def test_pages_and_filters(ws):
    case = Case(ws)
    ids = [case.buy("1")["id"] for _ in range(5)][::-1]
    practice = ok(case.prepare(quantity="1", mode="practice"), 201)["id"]
    ok(post(ws, f"/orders/{ids[0]}/close", outcome="cancelled"))

    def listed(**params):
        return ok(ws.client.get(f"{API}/orders", params=params))

    seen, cursor = [], None
    while True:
        found = listed(mode="real", limit=2, **{"cursor": cursor} if cursor else {})
        seen += [o["id"] for o in found["items"]]
        cursor = found["next_cursor"]
        if not cursor:
            break
    assert seen == ids
    assert [o["id"] for o in listed(mode="practice")["items"]] == [practice]
    assert [o["id"] for o in listed(status="cancelled")["items"]] == ids[:1]
    assert listed(account_id=str(uuid.uuid4()))["items"] == []
    assert ws.client.get(f"{API}/orders", params={"cursor": "x"}).status_code == 422
