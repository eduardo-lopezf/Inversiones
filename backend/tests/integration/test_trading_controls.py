import pytest

from tests.contract.test_trading_settings_api import rules
from tests.ledger_api import API, audited, create_listing
from tests.trading_api import Case, Phone, code_of, day, ok, post, shift


def actions(ws):
    return [(e["action"], e["outcome"]) for e in ws.client.get(f"{API}/audit-events").json()]


@pytest.fixture
def case(ws):
    return Case(ws, real=False)


def test_the_first_limits_need_a_second_factor_and_a_code(ws):
    listing = create_listing(ws)
    body = {"max_order_mxn": "100", "max_month_mxn": "100", "max_price_age_days": 1, "listing_ids": [listing]}
    assert code_of(post(ws, "/trading-limits", **body)) == "second_factor_required"
    phone = Phone(ws)
    assert code_of(post(ws, "/trading-limits", **body)) == "code_required"
    assert code_of(post(ws, "/trading-limits", **body, code=phone.wrong())) == "invalid_code"
    assert ok(ws.client.get(f"{API}/trading-settings"))["limits"] is None
    ok(post(ws, "/trading-limits", **body, code=phone.code()))


@pytest.mark.parametrize("change", [{"order": "10000.01"}, {"month": "15000.01"}, {"age": 2}, {"listings": "more"}])
def test_widening_needs_a_code(ws, case, change):
    if "listings" in change:
        change = {"listings": [case.a, case.b, create_listing(ws)]}
    before = case.settings()["limits"]
    assert code_of(case.limits(**change, code=False)) == "code_required"
    assert code_of(case.limits(**change, code=case.phone.wrong())) == "invalid_code"
    assert case.settings()["limits"] == before
    assert ok(case.limits(**change))["limits"] != before
    assert ("trading.limits", "denied") in actions(ws) and ("trading.limits", "ok") in actions(ws)


def test_reducing_does_not_need_a_code(ws, case):
    reduced = ok(case.limits("9000", "9000", 0, [case.a], code=False))["limits"]
    assert reduced == {"max_order_mxn": "9000", "max_month_mxn": "9000", "max_price_age_days": 0,
                       "listing_ids": [case.a]}
    # Reducir un número no permite ampliar otro sin código
    assert code_of(case.limits("8000", "9500", 0, [case.a], code=False)) == "code_required"


def test_pause_without_code_and_resume_only_with_it(ws, case):
    assert ok(case.control("PAUSE"))["paused"]
    assert code_of(case.control("RESUME")) == "code_required"
    assert code_of(case.control("RESUME", code=case.phone.wrong())) == "invalid_code"
    assert case.settings()["paused"]
    assert not ok(case.control("RESUME", code=case.phone.code()))["paused"]
    assert {("trading.pause", "ok"), ("trading.resume", "ok"), ("trading.resume", "denied")} <= set(actions(ws))


def test_enabling_real_orders_requires_everything_first(ws):
    case = Case(ws, limits=False, real=False)

    def missing():
        response = case.control("ENABLE_REAL", code=code)
        assert response.status_code == 409, response.text
        return response.json()["detail"]

    code = case.phone.code()
    assert "límites" in missing() and "compra" in missing()
    ok(case.limits())
    code = case.phone.code()
    assert "límites" not in missing()
    case.practice(case.a, "BUY", "1", "500")
    code = case.phone.code()
    assert "compra" not in missing() and "venta" in missing()
    case.practice(case.b, "SELL", "1", "250")
    assert case.settings()["practice"] == {"buy_done": True, "sell_done": True}
    assert code_of(case.control("ENABLE_REAL")) == "code_required"
    assert ok(case.control("ENABLE_REAL", code=case.phone.code()))["real_enabled"]


def test_the_target_must_be_coherent(ws, case):
    usd = create_listing(ws, "USD", "US", "USD")
    instruments = ok(ws.client.get(f"{API}/instruments"))
    instrument = next(i["id"] for i in instruments if case.a in [x["id"] for x in i["listings"]])
    twin = create_listing(ws, "AAA", "BMV", "MXN", instrument)
    half = [{"listing_id": case.a, "weight": "50"}]
    for targets, field in (
        ([{"listing_id": case.a, "weight": "99.9999999999"}], "targets"),
        ([*half, {"listing_id": usd, "weight": "50"}], "targets.1.listing_id"),
        ([*half, {"listing_id": twin, "weight": "50"}], "targets.1.listing_id"),
    ):
        response = post(ws, "/investment-rules", **rules(case, targets=targets))
        assert response.status_code == 422 and list(response.json()["fields"]) == [field], response.text
    ok(post(ws, "/investment-rules", **rules(case)))
    latest = ok(post(ws, "/investment-rules", **rules(case, tolerance="7", contribution_amount=None,
                                                      contribution_days=[])))
    assert [r["tolerance"] for r in latest["rules"]] == ["7"]


def test_the_sale_tax_rate_in_force(ws, superuser):
    case = Case(ws)
    for start, rate in ((day(-30), "0.05"), (day(-1), "0.2"), (day(-1), "0.1"), (day(1), "0.9")):
        ok(post(ws, "/sale-tax-rates", listing_id=case.b, rate=rate, valid_from=start, source=f"Desde {start}"))
    assert len(case.settings()["sale_tax_rates"]) == 3
    estimate = case.sell()["sale_estimate"]
    assert estimate == {"currency": "MXN", "gain": "1971", "tax": "197.1", "tax_rate": "0.1", "tax_country": "MX",
                        "tax_source": f"Desde {day(-1)}", "tax_valid_from": day(-1)}
    # Solo valen las tasas del país fiscal del espacio
    shift(superuser, "UPDATE workspace SET tax_country = 'US' WHERE id = :w", w=ws.id)
    assert case.settings()["sale_tax_rates"] == []
    assert case.sell("1")["sale_estimate"]["tax"] is None


def test_every_change_is_audited_without_amounts(ws, case):
    ok(post(ws, "/investment-rules", **rules(case)))
    ok(post(ws, "/sale-tax-rates", listing_id=case.b, rate="0.1", valid_from=day(), source="Prueba"))
    done = {action for action, outcome in actions(ws) if outcome == "ok"}
    assert {"trading.limits", "trading.fees", "trading.rules", "trading.sale_tax_rate"} <= done
    assert "10000" not in audited(ws) and "0.0025" not in audited(ws)
