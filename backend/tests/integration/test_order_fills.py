import pytest

from tests.ledger_api import API, confirm, create_account, record
from tests.trading_api import Case, code_of, day, ok, post, shift

FIRST = ("10", "500", "12.50", "2.00")
SECOND = ("9", "499.80", "11.25", "1.80")


@pytest.fixture
def case(ws):
    return Case(ws)


def correct(ws, transaction, **replacement):
    body = {"reason": "Error de captura"} | ({"replacement": replacement} if replacement else {})
    return ws.client.post(f"{API}/transactions/{transaction['id']}/corrections", json=body)


def movement(case, quantity, unit_price, fee, vat, **more):
    return {"account_id": case.account, "type": "BUY", "trade_date": day(), "listing_id": case.a,
            "quantity": quantity, "unit_price": unit_price, "fee": fee, "vat": vat} | more


def test_the_reference_purchase_in_two_parts(ws, case):
    order = case.placed()
    first = case.fill(order, *FIRST)
    partial = case.get(order)
    assert first["order_id"] == order["id"] and partial["transaction_ids"] == [first["id"]]
    assert (case.quantity(case.a), case.cash()) == ("110", "4985.5")
    assert (partial["status"], partial["reserved_cash"], partial["pending_quantity"]) == ("partial", "4513.05", "9")
    case.fill(order, *SECOND)
    filled = case.get(order)
    assert (case.quantity(case.a), case.cash()) == ("119", "474.25")
    assert (filled["status"], filled["reserved_cash"], filled["filled_quantity"]) == ("filled", "0", "19")
    assert filled["deviations"] == [] and filled["pending_quantity"] == "0"
    # Lo ejecutado consume lo que costó, no el precio límite
    assert case.settings()["usage"][0]["used_month_mxn"] == "9498.2"


def test_a_reversal_reopens_the_order_and_reserves_again(ws, case):
    order = case.placed()
    case.fill(order, *FIRST)
    second = case.fill(order, *SECOND)
    draft = ok(correct(ws, second), 201)
    reversal = ok(confirm(ws, draft["id"]))
    assert reversal["type"] == "REVERSAL" and reversal["order_id"] == order["id"]
    reopened = case.get(order)
    assert (reopened["status"], reopened["pending_quantity"], reopened["reserved_cash"]) == ("partial", "9", "4513.05")
    # Lo apartado de nuevo ya no está disponible para otra orden
    assert code_of(case.try_approve(case.buy("1", limit_price="480"))) == "insufficient_cash"


def test_a_correction_keeps_the_order(ws, case):
    order = case.placed()
    wrong = case.fill(order, "10", "501", "12.50", "2.00")
    assert "peor que el límite" in case.get(order)["deviations"][0]
    draft = ok(correct(ws, wrong, **movement(case, *FIRST)), 201)
    assert draft["deviations"] == []
    fixed = ok(confirm(ws, draft["id"]))
    assert fixed["order_id"] == order["id"]
    assert case.get(order)["filled_quantity"] == "10" and case.get(order)["deviations"] == []


def test_an_existing_movement_is_linked_by_correcting_it(ws, case):
    order = case.placed()
    loose = record(ws, case.account, "BUY", day(), listing_id=case.a, quantity="10", unit_price="500", fee="12.50",
                   vat="2.00")
    assert loose["order_id"] is None and case.get(order)["status"] == "captured"
    draft = ok(correct(ws, loose, **movement(case, *FIRST, order_id=order["id"])), 201)
    ok(confirm(ws, draft["id"]))
    assert case.get(order)["status"] == "partial" and case.quantity(case.a) == "110"


@pytest.mark.parametrize(
    ("args", "on", "expected"),
    [(("10", "500.01", "0", "0"), 0, "peor que el límite"), (("10", "499", "0", "0"), 0, None),
     (("20", "400", "0", "0"), 0, "se aprobaron 19"), (("10", "500", "0", "0"), -1, "anterior a la aprobación"),
     (("1.5", "500", "0", "0"), 0, "número entero")],
)
def test_differences_are_shown_before_confirming(ws, case, args, on, expected):
    order = case.placed()
    draft = ok(case.fill_draft(order, *args, on=day(on)), 201)
    assert [expected in d for d in draft["deviations"]] == ([True] if expected else [])
    ok(confirm(ws, draft["id"]))
    assert case.get(order)["deviations"] == draft["deviations"]


def test_the_comparison_uses_the_last_approved_terms(ws, case):
    order = case.approve(case.buy())
    ok(case.act(order, "terms", **case.terms(case.a, "BUY", "19", "400")))
    draft = ok(case.fill_draft(order, *FIRST), 201)
    assert not any("peor" in d for d in draft["deviations"])
    assert any("términos cambiaron" in d for d in draft["deviations"])
    assert "La orden no estaba en curso" in draft["deviations"]


def test_a_closed_order_still_accepts_what_really_happened(ws, case):
    order = case.placed()
    ok(case.act(order, "close", outcome="cancelled"))
    draft = ok(case.fill_draft(order, *FIRST), 201)
    assert draft["deviations"] == ["La orden no estaba en curso"]
    ok(confirm(ws, draft["id"]))
    closed = case.get(order)
    assert (closed["status"], closed["filled_quantity"], closed["reserved_cash"]) == ("cancelled", "10", "0")
    assert closed["deviations"] == ["La orden ya estaba cerrada cuando se registró una ejecución"]


def test_a_partial_order_keeps_what_was_executed_when_closed(ws, case):
    order = case.placed()
    case.fill(order, *FIRST)
    closed = ok(case.act(order, "close", outcome="cancelled"))
    assert (closed["status"], closed["filled_quantity"], closed["pending_quantity"]) == ("cancelled", "10", "0")
    assert closed["reserved_cash"] == "0" and case.settings()["usage"][0]["used_month_mxn"] == "5000"


def test_what_cannot_be_linked(ws, other, case):
    practice = ok(case.prepare(quantity="1", mode="practice"), 201)
    approved, never = case.placed(), case.buy("1")
    second = create_account(ws, "Otra")
    foreign = Case(other).placed()

    def reason(order, **changes):
        body = movement(case, *FIRST, order_id=order["id"]) | changes
        response = post(ws, "/transaction-drafts", **body)
        assert response.status_code == 422 and list(response.json()["fields"]) == ["order_id"], response.text
        return response.json()["fields"]["order_id"]

    assert "práctica" in reason(practice)
    assert "nunca se aprobó" in reason(never)
    assert "No existe" in reason(foreign)
    for change in ({"account_id": second}, {"listing_id": case.b}, {"type": "SELL"}):
        assert "otra cuenta, ETF u operación" in reason(approved, **change)
    deposit = post(ws, "/transaction-drafts", account_id=case.account, type="DEPOSIT", trade_date=day(),
                   currency="MXN", amount="1", order_id=approved["id"])
    assert deposit.json()["fields"] == {"order_id": "No aplica para este movimiento"}


def test_an_execution_from_last_month_does_not_use_this_month(ws, case, superuser):
    order = case.placed()
    case.fill(order, *FIRST)
    shift(superuser, "UPDATE transaction SET trade_date = trade_date - 40 WHERE order_id = :o", o=order["id"])
    assert case.settings()["usage"][0]["used_month_mxn"] == "4500"


def test_the_execution_is_audited(ws, case):
    order = case.placed()
    case.fill(order, *FIRST)
    events = ws.client.get(f"{API}/audit-events").json()
    assert [e["target"] for e in events if e["action"] == "order.fill"] == [order["id"]]
