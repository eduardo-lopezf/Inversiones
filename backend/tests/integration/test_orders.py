import uuid

import pytest

from app.trading import checks
from tests.ledger_api import API, audited, record
from tests.market_api import price
from tests.trading_api import Case, code_of, day, ok, post, shift, usd_listing


@pytest.fixture
def case(ws):
    return Case(ws)


def actions(ws):
    return [(e["action"], e["outcome"]) for e in ws.client.get(f"{API}/audit-events").json()]


def blocking(order):
    return [i["code"] for i in order["issues"] if i["blocking"]]


def warnings(order):
    return [i["code"] for i in order["issues"] if not i["blocking"]]


def test_reference_order(ws, case):
    order = case.buy(rationale="Aportación de enero")
    assert order["status"] == "prepared" and not order["can_capture"] and order["approved_at"] is None
    assert order["cost"] == {"currency": "MXN", "gross": "9500", "commission": "23.75", "vat": "3.8",
                             "total": "9527.55", "gross_mxn": "9500", "fx_to_base": None, "fx_date": None,
                             "fx_source": None}
    assert order["available_after"] == {"cash": "472.45", "quantity": "119"}
    assert order["reserved_cash"] == "0" and order["issues"] == []
    assert set(order["passed_checks"]) == {
        "trading_paused", "real_disabled", "limits_missing", "fees_missing", "listing_not_allowed", "order_limit",
        "month_limit", "insufficient_cash", "stale_price", "split_since",
    }
    assert (order["prepared_by"], order["rationale"]) == ("user", "Aportación de enero")
    approved = case.approve(order)
    assert approved["status"] == "approved" and approved["can_capture"] and approved["approved_at"]
    assert approved["reserved_cash"] == "9527.55" and approved["available_after"]["cash"] == "472.45"
    real = case.settings()["usage"][0]
    assert (real["used_month_mxn"], real["left_month_mxn"]) == ("9500", "5500")
    # Nada de esto toca el historial
    assert case.cash() == "10000" and case.quantity(case.a) == "100"


def test_a_sale_estimates_gain_and_reserves_shares(ws, case):
    order = case.approve(case.sell())
    assert order["cost"]["total"] == "9971" and order["sale_estimate"]["gain"] == "1971"
    assert order["sale_estimate"]["tax"] is None
    assert order["reserved_quantity"] == "40" and order["reserved_cash"] == "0"
    assert order["available_after"] == {"cash": "19971", "quantity": "160"}


@pytest.mark.parametrize(("quantity", "limit_price", "expected"),
                         [("21", "500", "order_limit"), ("1", "500", None)])
def test_order_limit(case, quantity, limit_price, expected):
    response = case.prepare(quantity=quantity, limit_price=limit_price)
    assert (code_of(response) if expected else None) == expected


def test_the_month_adds_what_is_executed_and_pending(case):
    case.approve(case.buy())
    rejected = case.prepare(case.b, "SELL", "40", "250")
    assert code_of(rejected) == "month_limit" and "5500" in rejected.json()["title"]
    ok(case.prepare(case.b, "SELL", "22", "250"), 201)


def test_an_order_that_reaches_the_limit_by_itself_can_be_placed(case):
    ok(case.limits("9500", "9500", code=False))
    assert case.placed()["status"] == "captured"


def test_dollars_use_the_recorded_rate(ws, case):
    listing = usd_listing(ws)
    ok(case.limits(listings=[listing]))
    record(ws, case.account, "DEPOSIT", day(), currency="USD", amount="600")
    order = ok(case.prepare(listing, quantity="10", limit_price="50"), 201)
    assert order["cost"]["gross_mxn"] == "9000" and order["cost"]["currency"] == "USD"
    assert (order["cost"]["fx_to_base"], order["cost"]["fx_date"]) == ("18", day())
    assert case.approve(order)["reserved_cash"] == "501.45"
    assert case.settings()["usage"][0]["used_month_mxn"] == "9000"


def test_configuration_is_required(ws):
    case = Case(ws, limits=False, real=False)
    found = case.prepare()
    assert (found.status_code, code_of(found)) == (409, "real_disabled")
    assert "límites" in found.json()["detail"]


def test_only_allowed_listings(case):
    ok(case.limits(listings=[case.a], code=False))
    assert code_of(case.prepare(case.b, "SELL", "1", "250")) == "listing_not_allowed"


def test_an_account_without_commission(ws, case):
    from tests.ledger_api import create_account
    assert code_of(case.prepare(account_id=create_account(ws, "Otra"))) == "fees_missing"


def test_missing_funds_warn_when_preparing_and_block_the_approval(ws, case):
    ok(case.limits("50000", "100000"))
    buying = case.buy("20")
    assert blocking(buying) == ["insufficient_cash"]
    code = case.phone.code()
    assert code_of(case.try_approve(buying, code)) == "insufficient_cash"
    # El código no se gastó
    assert ok(case.try_approve(case.buy("19"), code))["status"] == "approved"
    selling = ok(case.prepare(case.a, "SELL", "101", "490"), 201)
    assert code_of(case.try_approve(selling)) == "insufficient_position"
    assert ("order.approve", "denied") in actions(ws)


def test_old_or_missing_prices(ws, case, superuser):
    order = case.buy()
    shift(superuser, "UPDATE price SET price_date = price_date - 2 WHERE workspace_id = :w", w=ws.id)
    assert blocking(case.get(order)) == ["stale_price"]
    assert code_of(case.try_approve(order)) == "stale_price"
    ok(price(ws, case.a, day(), "500"), 201)
    assert case.approve(order)["can_capture"]


def test_an_old_exchange_rate(ws, case, superuser):
    listing = usd_listing(ws)
    ok(case.limits(listings=[listing]))
    record(ws, case.account, "DEPOSIT", day(), currency="USD", amount="600")
    shift(superuser, "UPDATE fx_rate SET rate_date = rate_date - 2 WHERE workspace_id = :w", w=ws.id)
    order = ok(case.prepare(listing, quantity="1", limit_price="50"), 201)
    assert code_of(case.try_approve(order)) == "stale_fx"


@pytest.mark.parametrize(("listing", "side", "limit_price", "warns"),
                         [("a", "BUY", "525", False), ("a", "BUY", "525.01", True), ("a", "BUY", "100", False),
                          ("b", "SELL", "237.5", False), ("b", "SELL", "237.49", True), ("b", "SELL", "400", False)])
def test_a_price_far_from_the_reference_warns(case, listing, side, limit_price, warns):
    order = ok(case.prepare(getattr(case, listing), side, "1", limit_price), 201)
    assert warnings(order) == (["price_far"] if warns else [])
    assert case.approve(order)["can_capture"]


@pytest.mark.parametrize(
    "change",
    [{"account_id": "other"}, {"listing_id": "b"}, {"side": "SELL"}, {"quantity": "18"}, {"limit_price": "499.99"},
     {"valid_until": day(3)}],
)
def test_changing_any_term_needs_another_approval(ws, case, change):
    from tests.ledger_api import create_account
    if "account_id" in change:
        change = {"account_id": create_account(ws, "Otra")}
        ok(post(ws, "/trading-fees", **change, commission_rate="0", vat_rate="0"))
    if "listing_id" in change:
        change = {"listing_id": case.b}
    order = case.approve(case.buy())
    changed = ok(case.act(order, "terms", **case.terms(case.a, "BUY", "19", "500") | change))
    assert changed["status"] == "prepared" and not changed["can_capture"]
    assert changed["terms_id"] != order["terms_id"] and changed["reserved_cash"] == "0"
    # Ni aprobar ni capturar valen con lo que se veía antes
    assert code_of(case.try_approve(order)) == "terms_changed"
    assert code_of(case.act(order, "capture", terms_id=order["terms_id"])) == "terms_changed"
    assert code_of(case.act(changed, "capture", terms_id=changed["terms_id"])) == "wrong_status"


def test_a_pause_invalidates_what_was_approved(ws, case):
    order, placed = case.approve(case.buy("5")), case.placed(quantity="5")
    ok(case.control("PAUSE"))
    assert case.get(order)["status"] == "prepared" and "trading_paused" in blocking(case.get(order))
    assert case.get(placed)["status"] == "captured" and case.get(placed)["needs_confirmation"]
    assert case.get(placed)["reserved_cash"] != "0"
    assert code_of(case.try_approve(order)) == code_of(case.prepare()) == "trading_paused"
    ok(case.control("RESUME", code=case.phone.code()))
    assert case.get(order)["status"] == "prepared"
    assert not case.get(placed)["needs_confirmation"]
    assert case.approve(order)["can_capture"]


def test_expiration(ws, case, superuser):
    order, placed = case.approve(case.buy("5")), case.placed(quantity="5")
    shift(superuser, "UPDATE order_terms SET valid_until = valid_until - 10 WHERE workspace_id = :w", w=ws.id)
    expired = case.get(order)
    assert expired["status"] == "expired" and expired["reserved_cash"] == "0"
    assert code_of(case.act(order, "capture", terms_id=order["terms_id"])) == "wrong_status"
    assert case.get(placed)["status"] == "captured" and case.get(placed)["needs_confirmation"]
    closed = ok(case.act(placed, "close", outcome="expired"))
    assert closed["status"] == "expired" and closed["reserved_cash"] == "0"


def test_a_split_after_the_terms(ws, case):
    order, placed = case.approve(case.buy("5")), case.placed(quantity="5")
    record(ws, case.account, "SPLIT", day(), listing_id=case.a, split_from="1", split_to="2")
    assert blocking(case.get(order)) == ["split_since"] and not case.get(order)["can_capture"]
    assert code_of(case.act(order, "capture", terms_id=order["terms_id"])) == "split_since"
    assert case.get(placed)["needs_confirmation"]
    renewed = ok(case.act(order, "terms", **case.terms(case.a, "BUY", "10", "250")))
    assert "split_since" in renewed["passed_checks"]


def test_repeating_an_action_changes_nothing(ws, case, rows):
    order = case.approve(case.buy())
    assert case.try_approve(order, "000000").json()["approved_at"] == order["approved_at"]
    placed = case.capture(order)
    assert case.capture(order)["history"] == placed["history"]
    closed = ok(case.act(order, "close", outcome="cancelled"))
    assert ok(case.act(order, "close", outcome="cancelled"))["history"] == closed["history"]
    assert len(rows("SELECT id FROM order_approval WHERE workspace_id = :w", w=ws.id)) == 1


def test_only_real_orders_need_real_enabled(ws):
    case = Case(ws, real=False)
    assert code_of(case.prepare()) == "real_disabled"
    ok(case.prepare(mode="practice"), 201)


def test_the_default_validity_skips_weekends():
    from datetime import date

    from app.trading.orders import _default_validity
    week = [date(2026, 12, d) for d in range(21, 28)]
    assert [_default_validity(d).day for d in week] == [21, 22, 23, 24, 25, 28, 28]


def test_the_cap_only_counts_what_a_token_prepared(ws, case, superuser, monkeypatch):
    from app.identity.context import Context
    from app.trading import orders
    from app.trading.schemas import OrderInput
    monkeypatch.setattr(checks, "MAX_PREPARED_BY_TOKENS", 2)
    ctx = Context(ws.id and ws.user_id, ws.id, token_id=uuid.uuid4())

    def by_token():
        body = {"request_id": uuid.uuid4().hex, "mode": "real"} | case.terms(case.a, "BUY", "1", "500")
        return orders.prepare(ctx, OrderInput.model_validate(body))

    for _ in range(3):
        case.buy("1")
    assert [by_token().prepared_by for _ in range(2)] == ["api_token"] * 2
    with pytest.raises(checks.Problem, match="too_many_prepared"):
        by_token()
    case.buy("1")


def test_every_step_is_audited_without_amounts_or_codes(ws, case):
    order = case.placed()
    ok(case.act(order, "close", outcome="cancelled"))
    case.prepare(quantity="999")
    done = actions(ws)
    for step in ("prepare", "approve", "capture", "close"):
        assert (f"order.{step}", "ok") in done
    assert ("order.prepare", "denied") in done
    assert "9500" not in audited(ws) and "500" not in audited(ws)
