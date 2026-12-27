import pytest

from tests.ledger_api import API, record
from tests.market_api import portfolio, price
from tests.trading_api import Case, code_of, day, ok, shift


@pytest.fixture
def case(ws):
    return Case(ws, real=False)


def real_state(case):
    settings = case.settings()
    return portfolio(case.ws), settings["usage"][0], ok(case.ws.client.get(f"{API}/transactions"))


def test_the_complete_process_changes_nothing_real(case):
    before = real_state(case)
    case.practice(case.a, "BUY", "19", "500")
    sold = case.practice(case.b, "SELL", "20", "250")
    assert sold["status"] == "filled" and sold["transaction_ids"] == []
    assert real_state(case) == before
    practice = case.settings()["usage"][1]
    assert (practice["used_month_mxn"], practice["left_month_mxn"]) == ("14500", "500")
    assert case.settings()["practice"] == {"buy_done": True, "sell_done": True}


def test_it_starts_from_the_real_account_plus_fictitious_cash(case):
    order = ok(case.prepare(quantity="19", mode="practice"), 201)
    # 10,000.00 reales y 100,000.00 ficticios
    assert order["available_after"] == {"cash": "100472.45", "quantity": "119"}


def test_the_simulated_execution_in_parts(case):
    order = ok(case.prepare(quantity="19", mode="practice"), 201)
    assert code_of(case.act(order, "practice-fills", quantity="1", price="500")) == "wrong_status"
    case.capture(case.approve(order))
    partial = ok(case.act(order, "practice-fills", quantity="10", price="500"))
    assert (partial["status"], partial["pending_quantity"], partial["reserved_cash"]) == ("partial", "9", "4513.05")
    for body, field in (({"quantity": "10", "price": "500"}, "quantity"), ({"quantity": "1", "price": "501"}, "price"),
                        ({"quantity": "0.5", "price": "500"}, "quantity")):
        response = case.act(order, "practice-fills", **body)
        assert response.status_code == 422 and list(response.json()["fields"]) == [field]
    assert ok(case.act(order, "practice-fills", quantity="9", price="499.80"))["status"] == "filled"
    # Lo comprado en la práctica se puede vender en la práctica
    later = ok(case.prepare(quantity="1", mode="practice"), 201)
    assert later["available_after"]["quantity"] == "120"


def test_practice_and_real_limits_are_counted_apart(ws):
    case = Case(ws)
    case.practice(case.a, "BUY", "19", "500")
    assert code_of(case.prepare(quantity="12", mode="practice")) == "month_limit"
    case.approve(case.buy())
    assert [u["used_month_mxn"] for u in case.settings()["usage"]] == ["9500", "9500"]


def test_a_real_order_cannot_be_simulated(ws):
    case = Case(ws)
    order = case.placed()
    assert code_of(case.act(order, "practice-fills", quantity="1", price="500")) == "not_practice"
    assert case.get(order)["filled_quantity"] == "0"


def test_reset(case):
    case.practice(case.a, "BUY", "19", "500")
    open_ = ok(case.prepare(quantity="1", mode="practice"), 201)
    case.approve(open_)
    ok(case.control("PRACTICE_RESET"))
    assert case.get(open_)["status"] == "cancelled"
    assert case.settings()["usage"][1]["used_month_mxn"] == "0"
    # Lo ya practicado sigue contando para habilitar órdenes reales
    assert case.settings()["practice"]["buy_done"]
    assert ok(case.prepare(quantity="1", mode="practice"), 201)["available_after"]["quantity"] == "101"


def test_a_real_movement_that_breaks_the_practice_asks_for_a_reset(ws, case):
    ok(case.limits("60000", "60000"))
    case.practice(case.b, "SELL", "150", "250")
    record(ws, case.account, "SELL", day(), listing_id=case.b, quantity="100", unit_price="250")
    assert code_of(case.prepare(quantity="1", mode="practice")) == "practice_reset_required"
    ok(case.control("PRACTICE_RESET"))
    ok(case.prepare(quantity="1", mode="practice"), 201)


def test_without_limits_only_the_price_age_applies(ws, superuser):
    case = Case(ws, limits=False, real=False)
    order = ok(case.prepare(quantity="100", mode="practice"), 201)
    assert "order_limit" not in order["passed_checks"]
    move = "UPDATE price SET price_date = :d WHERE workspace_id = :w"
    shift(superuser, move, w=ws.id, d=day(-7))
    assert "stale_price" in case.get(order)["passed_checks"]
    shift(superuser, move, w=ws.id, d=day(-8))
    assert code_of(case.try_approve(order)) == "stale_price"
    ok(price(ws, case.a, day(), "500"), 201)
    assert case.approve(order)["status"] == "approved"
