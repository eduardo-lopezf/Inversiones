import pytest

from tests.contract_schema import assert_matches
from tests.ledger_api import API, create_account, create_listing
from tests.trading_api import Case, day, enable_real, post


def rules(case, **changes):
    return {"account_id": case.account, "currency": "MXN", "tolerance": "5", "allow_sells": True,
            "contribution_amount": "10000", "contribution_days": [15, 1],
            "targets": [{"listing_id": case.a, "weight": "60"}, {"listing_id": case.b, "weight": "40"}]} | changes


def test_responses_match_the_contract(ws, other):
    case = Case(ws)
    enable_real(ws)
    limits = {"max_order_mxn": "9000", "max_month_mxn": "15000", "max_price_age_days": 1, "listing_ids": [case.a]}
    tax = {"listing_id": case.b, "rate": "0.1", "valid_from": "2026-01-01", "source": "Tasa ficticia"}
    fees = {"account_id": case.account, "commission_rate": "0.0025", "vat_rate": "0.16"}
    for path, body in (("/trading-control", {"kind": "PAUSE"}), ("/trading-limits", limits), ("/trading-fees", fees),
                       ("/investment-rules", rules(case)), ("/sale-tax-rates", tax)):
        assert_matches(post(ws, path, **body), "post", path, 200)
        assert_matches(post(ws, path, **body, extra=1), "post", path, 422)
    found = assert_matches(ws.client.get(f"{API}/trading-settings"), "get", "/trading-settings", 200).json()
    assert found["paused"] and found["real_enabled"]
    assert found["limits"] == limits
    assert found["fees"] == [fees]
    assert found["rules"] == [rules(case, contribution_days=[1, 15])]
    assert found["sale_tax_rates"] == [tax | {"country": "MX"}]
    assert [u["mode"] for u in found["usage"]] == ["real", "practice"]

    empty = assert_matches(other.client.get(f"{API}/trading-settings"), "get", "/trading-settings", 200).json()
    assert empty["limits"] is None and empty["fees"] == empty["rules"] == empty["sale_tax_rates"] == []
    assert not empty["paused"] and not empty["real_enabled"]
    assert_matches(post(other, "/trading-control", kind="ENABLE_REAL"), "post", "/trading-control", 409)


def test_nothing_of_another_workspace_can_be_used(ws, other):
    case, theirs = Case(ws), Case(other)
    listings = [{"listing_id": theirs.a, "weight": "100"}]
    attempts = [
        ("/trading-limits", {"max_order_mxn": "1", "max_month_mxn": "1", "max_price_age_days": 0,
                             "listing_ids": [theirs.a], "code": case.phone.code()}, "listing_ids"),
        ("/trading-fees", {"account_id": theirs.account, "commission_rate": "0", "vat_rate": "0"}, "account_id"),
        ("/investment-rules", rules(case, account_id=theirs.account), "account_id"),
        ("/investment-rules", rules(case, targets=listings), "targets.0.listing_id"),
        ("/sale-tax-rates", {"listing_id": theirs.a, "rate": "0", "valid_from": day(), "source": "x"}, "listing_id"),
    ]
    for path, body, field in attempts:
        response = post(ws, path, **body)
        assert response.status_code == 422 and list(response.json()["fields"]) == [field], response.text


@pytest.mark.parametrize(
    ("path", "change", "field"),
    [("/trading-limits", {"max_order_mxn": "0"}, "max_order_mxn"),
     ("/trading-limits", {"max_order_mxn": "1.001"}, "max_order_mxn"),
     ("/trading-limits", {"max_order_mxn": 5}, "max_order_mxn"),
     ("/trading-limits", {"max_month_mxn": "99"}, "max_month_mxn"),
     ("/trading-limits", {"max_price_age_days": 8}, "max_price_age_days"),
     ("/trading-limits", {"listing_ids": []}, "listing_ids"),
     ("/trading-fees", {"commission_rate": "0.0501"}, "commission_rate"),
     ("/trading-fees", {"vat_rate": "-0.1"}, "vat_rate"),
     ("/investment-rules", {"tolerance": "0"}, "tolerance"), ("/investment-rules", {"tolerance": "51"}, "tolerance"),
     ("/investment-rules", {"contribution_days": [29]}, "contribution_days.0"),
     ("/investment-rules", {"contribution_days": [1, 1]}, "contribution_days"),
     ("/investment-rules", {"contribution_days": [1, 2, 3, 4, 5]}, "contribution_days"),
     ("/investment-rules", {"contribution_amount": None}, "contribution_amount"),
     ("/investment-rules", {"contribution_amount": "0"}, "contribution_amount"),
     ("/sale-tax-rates", {"rate": "1.1"}, "rate"), ("/sale-tax-rates", {"source": " "}, "source"),
     ("/sale-tax-rates", {"country": "US"}, "country")],
)
def test_invalid_values(ws, path, change, field):
    account, a, b = create_account(ws), create_listing(ws), create_listing(ws)
    bodies = {
        "/trading-limits": {"max_order_mxn": "100", "max_month_mxn": "100", "max_price_age_days": 1,
                            "listing_ids": [a]},
        "/trading-fees": {"account_id": account, "commission_rate": "0", "vat_rate": "0"},
        "/investment-rules": {
            "account_id": account, "currency": "MXN", "tolerance": "5", "allow_sells": False,
            "contribution_amount": "1", "contribution_days": [1],
            "targets": [{"listing_id": a, "weight": "50"}, {"listing_id": b, "weight": "50"}],
        },
        "/sale-tax-rates": {"listing_id": a, "rate": "0.1", "valid_from": day(), "source": "Prueba"},
    }
    response = post(ws, path, **bodies[path] | change)
    assert response.status_code == 422 and list(response.json()["fields"]) == [field], response.text
