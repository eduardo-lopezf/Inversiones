import uuid

import pytest

from tests.ledger_api import API, create_listing, record
from tests.market_api import portfolio, price
from tests.trading_api import Case, code_of, day, ok, post, shift, today


@pytest.fixture
def case(ws):
    case = Case(ws)
    case.rules()
    return case


def orders(case):
    return ok(case.ws.client.get(f"{API}/orders"))["items"]


def test_the_contribution_of_the_reference_case(case):
    found = ok(case.preview())
    [order] = found["orders"]
    assert (order["ticker"], order["side"], order["quantity"], order["limit_price"]) == ("AAA", "BUY", "19", "500")
    assert (order["cost"]["total"], found["leftover"], found["amount"]) == ("9527.55", "472.45", "10000")
    assert [(a["value"], a["weight"], a["target"], a["gap"]) for a in found["allocation"]] == [
        ("50000", "50", "60", "16000"), ("50000", "50", "40", "-6000")]
    assert found["next_buys"] == found["notes"] == [] and found["fx"] is None
    assert orders(case) == []


def test_the_rebalance_of_the_reference_case(ws, case):
    ok(post(ws, "/sale-tax-rates", listing_id=case.b, rate="0.1", valid_from=day(), source="Tasa ficticia"))
    found = ok(case.preview("REBALANCE"))
    [sale], [buy] = found["orders"], found["next_buys"]
    assert (sale["ticker"], sale["side"], sale["quantity"], sale["cost"]["total"]) == ("BBB", "SELL", "40", "9971")
    assert (sale["sale_estimate"]["gain"], sale["sale_estimate"]["tax"]) == ("1971", "197.1")
    assert (buy["ticker"], buy["quantity"], buy["cost"]["total"]) == ("AAA", "19", "9527.55")
    assert found["leftover"] == "443.45" and "previstas" in found["notes"][0]
    # Las compras no se preparan: ese dinero todavía no existe
    assert [o["side"] for o in ok(case.propose("REBALANCE"), 201)["orders"]] == ["SELL"]


def test_each_order_waits_for_its_own_approval(case):
    [order] = ok(case.propose(rationale="Aportación de enero"), 201)["orders"]
    assert (order["status"], order["proposal_kind"], order["rationale"]) == (
        "prepared", "CONTRIBUTION", "Aportación de enero")
    assert case.approve(order)["status"] == "approved"


def test_without_sales_there_is_no_rebalance(case):
    case.rules(allow_sells=False)
    found = ok(case.preview("REBALANCE"))
    assert found["orders"] == found["next_buys"] == [] and "no permiten ventas" in found["notes"][0]
    assert code_of(case.propose("REBALANCE")) == "nothing_to_prepare"


def test_within_the_tolerance_nothing_is_sold(case):
    case.rules(tolerance="10")
    found = ok(case.preview("REBALANCE"))
    assert found["orders"] == [] and "tolerancia de 10 puntos" in found["notes"][0]


def test_a_missing_or_old_price_stops_the_calculation(ws, superuser, case):
    shift(superuser, "UPDATE price SET price_date = :d WHERE workspace_id = :w AND listing_id = :l",
          w=ws.id, d=day(-2), l=case.b)
    for response in (case.preview(), case.propose()):
        assert response.status_code == 422 and code_of(response) == "stale_price"
        assert "BBB (SIC)" in response.json()["detail"] and "AAA" not in response.json()["detail"]
    ok(price(ws, case.b, day(), "250"), 201)
    case.rules(targets=[{"listing_id": create_listing(ws, "NEW"), "weight": "100"}])
    assert "NEW (SIC): falta" in case.preview().json()["detail"]
    assert orders(case) == []


def test_the_exchange_rate_counts_only_when_needed(ws, superuser, case):
    instruments = ok(ws.client.get(f"{API}/instruments"))
    instrument = next(i["id"] for i in instruments if case.a in [x["id"] for x in i["listings"]])
    twin = create_listing(ws, "AAA", "US", "USD", instrument)
    record(ws, case.account, "DEPOSIT", day(), currency="USD", amount="1000")
    ok(price(ws, twin, day(), "25"), 201)
    # Sin títulos en EE. UU., no hace falta
    assert ok(case.preview())["fx"] is None
    ok(ws.client.post(f"{API}/fx-rates", json={"rate_date": day(), "rate": "20", "source": "Manual"}), 201)
    record(ws, case.account, "BUY", day(), listing_id=twin, quantity="4", unit_price="25", fx_to_base="20",
           fx_date=day(), fx_source="Manual")
    found = ok(case.preview())
    # El mismo ETF en dos mercados: 50,000 + 4 × 25 × 20
    assert found["allocation"][0]["value"] == "52000" and found["fx"]["rate"] == "20"
    shift(superuser, "UPDATE fx_rate SET rate_date = :d WHERE workspace_id = :w", w=ws.id, d=day(-2))
    assert code_of(case.preview()) == "stale_fx"


def test_a_rebalance_sells_only_from_the_chosen_market(ws, case):
    instruments = ok(ws.client.get(f"{API}/instruments"))
    instrument = next(i["id"] for i in instruments if case.b in [x["id"] for x in i["listings"]])
    local = create_listing(ws, "BBB", "BMV", "MXN", instrument)
    ok(price(ws, local, day(), "250"), 201)
    record(ws, case.account, "OPENING", "2026-01-02", listing_id=local, quantity="5", opening_cost="1000")
    ok(case.limits(listings=[case.a, case.b, local]))
    case.rules(targets=[{"listing_id": case.a, "weight": "60"}, {"listing_id": local, "weight": "40"}])
    found = ok(case.preview("REBALANCE"))
    assert (found["orders"][0]["listing_id"], found["orders"][0]["quantity"]) == (local, "5")
    assert "Solo hay 5 títulos disponibles de BBB" in found["notes"][0]


def test_an_unknown_cost_or_rate_is_shown_as_missing(ws, case):
    assert ok(case.preview("REBALANCE"))["orders"][0]["sale_estimate"]["tax"] is None
    listing = create_listing(ws, "SIN")
    ok(price(ws, listing, day(), "100"), 201)
    record(ws, case.account, "OPENING", "2026-01-02", listing_id=listing, quantity="100")
    ok(case.limits(listings=[case.a, case.b, listing]))
    case.rules(targets=[{"listing_id": case.a, "weight": "99"}, {"listing_id": listing, "weight": "1"}])
    [sale] = ok(case.preview("REBALANCE"))["orders"]
    assert sale["ticker"] == "SIN" and sale["sale_estimate"]["gain"] is sale["sale_estimate"]["tax"] is None


def test_what_reduces_a_contribution_is_explained(ws, case):
    found = ok(case.preview(amount="20000"))
    assert found["notes"][0] == "Se redujo a los 10000 MXN disponibles en la cuenta."
    assert found["orders"][0]["quantity"] == "19" and found["leftover"] == "472.45"
    assert "un título completo" in ok(case.preview(amount="100"))["notes"][0]
    assert code_of(case.propose(amount="100")) == "nothing_to_prepare"
    # Una venta aprobada consume 9,500.00 del mes sin tocar el efectivo
    case.approve(case.sell("38"))
    found = ok(case.preview())
    assert (found["orders"][0]["quantity"], found["leftover"]) == ("11", "4484.05")
    assert "mensual" in found["notes"][0] and "en curso en esta cuenta: 1" in found["notes"][1]


def test_etfs_outside_the_rules_are_mentioned(case):
    case.rules(targets=[{"listing_id": case.a, "weight": "100"}])
    assert "BBB" in ok(case.preview())["notes"][0]


def test_a_repeated_request_returns_the_same_orders(ws, case, rows):
    body = {"request_id": uuid.uuid4().hex, "amount": "10000"}
    first = ok(case.propose(**body), 201)
    ok(price(ws, case.a, day(), "400"), 201)
    again = ok(case.propose(**body), 201)
    assert again["proposal"] == first["proposal"] and [o["id"] for o in again["orders"]] == [first["orders"][0]["id"]]
    assert code_of(case.propose(**body | {"amount": "9000"})) == "request_reused"
    assert code_of(case.prepare(request_id=body["request_id"])) == "request_reused"
    order = {"request_id": uuid.uuid4().hex}
    ok(case.prepare(**order), 201)
    assert code_of(case.propose(**order)) == "request_reused"
    assert rows("SELECT count(*) AS n FROM order_proposal WHERE workspace_id = :w", w=ws.id) == [{"n": 1}]


def test_all_or_none(ws, case, rows):
    """El paro impide todas, y nada queda a medias."""
    record(ws, case.account, "DEPOSIT", day(), currency="MXN", amount="90000")
    ok(case.limits("50000", "100000"))
    assert len(ok(case.preview(amount="100000"))["orders"]) == 2
    ok(case.control("PAUSE"))
    assert code_of(case.propose(amount="100000")) == "trading_paused"
    for table in ("order_proposal", "trade_order", "trading_request"):
        assert rows(f"SELECT count(*) AS n FROM {table} WHERE workspace_id = :w", w=ws.id) == [{"n": 0}]
    ok(case.control("RESUME", code=case.phone.code()))
    made = ok(case.propose(amount="100000"), 201)["orders"]
    assert [o["ticker"] for o in made] == ["AAA", "BBB"]


def test_practice_changes_nothing_real(ws, case):
    before = portfolio(ws)
    [order] = ok(case.propose(mode="practice"), 201)["orders"]
    assert order["mode"] == "practice" and portfolio(ws) == before


def test_real_proposals_need_limits_and_real_orders(ws):
    case = Case(ws, limits=False, real=False)
    case.rules()
    assert code_of(case.preview()) == "limits_missing"
    ok(case.preview(mode="practice"))
    ok(case.limits())
    assert code_of(case.propose()) == "real_disabled"


def test_a_due_contribution_is_announced_until_a_real_proposal(ws, superuser, case):
    def due():
        return case.settings()["contributions_due"]

    case.rules(contribution_days=[min(today().day, 28)])
    scheduled = today().replace(day=min(today().day, 28)).isoformat()
    # Las reglas se capturaron hoy: todavía no toca
    if today().day <= 28:
        assert due() == []
    shift(superuser, "UPDATE investment_rules SET recorded_at = recorded_at - interval '40 days' "
                     "WHERE workspace_id = :w", w=ws.id)
    expected = [{"account_id": case.account, "due_date": scheduled, "amount": "10000", "currency": "MXN"}]
    assert due() == expected
    ok(case.propose(mode="practice"), 201)
    ok(case.preview())
    assert due() == expected
    ok(case.propose(), 201)
    assert due() == []


def test_the_amount_comes_from_the_rules_or_the_request(case):
    case.rules(contribution_amount=None)
    assert list(case.preview().json()["fields"]) == ["amount"]
    assert list(case.preview("REBALANCE", amount="1").json()["fields"]) == ["amount"]
    assert ok(case.preview(amount="5000"))["amount"] == "5000"
