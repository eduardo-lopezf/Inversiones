import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.contracts_api import bim_account, cede, prlv, record_contract
from tests.ledger_api import API, create_account, create_listing, record
from tests.market_api import portfolio, price, rate

USD = {"fx_to_base": "18", "fx_date": "2026-01-05", "fx_source": "Prueba"}


@pytest.fixture
def account(ws):
    return create_account(ws)


@pytest.fixture
def listings(ws, account):
    """El mismo ETF en el SIC y en EE. UU., más 200 USD con los que se compró el segundo."""
    sic = create_listing(ws, "DEMO")
    instrument = next(i["id"] for i in ws.client.get(f"{API}/instruments").json() if i["listings"][0]["id"] == sic)
    us = create_listing(ws, "DEMO", "US", "USD", instrument)
    record(ws, account, "OPENING", "2026-01-02", listing_id=sic, quantity="10", opening_cost="1000")
    record(ws, account, "DEPOSIT", "2026-01-02", amount="200", currency="USD")
    record(ws, account, "BUY", "2026-01-05", listing_id=us, quantity="2", unit_price="100", **USD)
    return sic, us


def test_valued_portfolio(ws, listings):
    sic, us = listings
    assert_matches(price(ws, sic, "2026-01-09", "120"), "post", "/prices", 201)
    assert_matches(price(ws, us, "2026-01-09", "110"), "post", "/prices", 201)
    assert_matches(rate(ws, "2026-01-09", "17.5"), "post", "/fx-rates", 201)
    body = assert_matches(
        ws.client.get(f"{API}/portfolio", params={"as_of": "2026-01-09"}), "get", "/portfolio", 200
    ).json()
    assert (body["complete"], body["missing"], body["total_mxn"]) == (True, [], "5050")
    assert (body["cost_mxn"], body["unrealized_gain_mxn"], body["unrealized_return_pct"]) == (
        "4600", "450", "9.7826086957")
    dollars = next(p for p in body["positions"] if p["listing_id"] == us)
    assert (dollars["value"], dollars["value_mxn"], dollars["cost_mxn"]) == ("220", "3850", "3600")
    assert (dollars["asset_effect_mxn"], dollars["fx_effect_mxn"], dollars["unrealized_gain_mxn"]) == (
        "350", "-100", "250")
    assert dollars["fx"]["value"] == "17.5" and dollars["price"]["source"] == "Bancanet"
    pesos = next(p for p in body["positions"] if p["listing_id"] == sic)
    assert pesos["fx"] is None

    [exposure] = body["exposure"]
    assert (exposure["value_mxn"], exposure["share_pct"]) == ("5050", "100")
    assert [(x["ticker"], x["market"], x["value_mxn"]) for x in exposure["listings"]] == [
        ("DEMO", "SIC", "1200"), ("DEMO", "US", "3850")]


def test_removing_a_price_names_what_is_missing(ws, listings):
    sic, us = listings
    price(ws, us, "2026-01-09", "110")
    rate(ws, "2026-01-09", "17.5")
    body = portfolio(ws, as_of="2026-01-09")
    assert (body["complete"], body["missing"], body["total_mxn"]) == (False, ["Precio de DEMO (SIC)"], "3850")
    assert (body["unrealized_gain_mxn"], body["unrealized_return_pct"], body["cost_mxn"]) == (None, None, "4600")
    assert (body["exposure"][0]["value_mxn"], body["exposure"][0]["share_pct"]) == (None, None)


def test_dollars_in_cash_are_converted_except_when_filtering_by_market(ws, account, listings):
    sic, _ = listings
    record(ws, account, "DEPOSIT", "2026-01-06", amount="10", currency="USD")
    price(ws, sic, "2026-01-09", "100")
    rate(ws, "2026-01-09", "20")
    body = portfolio(ws, as_of="2026-01-09")
    assert body["cash"][0]["value_mxn"] == "200" and body["total_mxn"] == "1200"
    market = portfolio(ws, as_of="2026-01-09", market="SIC")
    assert (market["total_mxn"], market["cash"], market["includes_cash"], market["complete"]) == (
        "1000", [], False, True)


@pytest.mark.parametrize(
    ("change", "field"),
    [({"value": "0"}, "value"), ({"value": "-1"}, "value"), ({"value": 5.5}, "value"), ({"source": " "}, "source"),
     ({"price_date": "2999-01-01"}, "price_date"), ({"listing_id": str(uuid.uuid4())}, "listing_id"),
     ({"kind": "close"}, "kind")],
)
def test_price_validation(ws, listings, change, field):
    body = {"listing_id": listings[0], "price_date": "2026-01-09", "value": "1", "source": "Bancanet", **change}
    response = ws.client.post(f"{API}/prices", json=body)
    assert (response.status_code, set(response.json()["fields"])) == (422, {field})


def test_rate_validation(ws):
    assert set(rate(ws, "2999-01-01", "17").json()["fields"]) == {"rate_date"}
    assert set(rate(ws, "2026-01-09", "0").json()["fields"]) == {"rate"}


def test_latest_prices_and_rate(ws, listings):
    assert ws.client.get(f"{API}/prices").json() == []
    assert ws.client.get(f"{API}/fx-rates").json() is None
    price(ws, listings[0], "2026-01-08", "119")
    price(ws, listings[0], "2026-01-09", "120")
    rate(ws, "2026-01-09", "17.5")
    [latest] = assert_matches(ws.client.get(f"{API}/prices"), "get", "/prices", 200).json()
    assert (latest["listing_id"], latest["value"], latest["date"]) == (listings[0], "120", "2026-01-09")
    assert assert_matches(ws.client.get(f"{API}/fx-rates"), "get", "/fx-rates", 200).json()["value"] == "17.5"


def test_refresh_without_a_token(ws):
    assert_matches(ws.client.post(f"{API}/fx-rates/refresh"), "post", "/fx-rates/refresh", 409)


def test_income_by_period(ws, account, listings):
    sic, us = listings
    dividend = {"listing_id": sic, "currency": "MXN"}
    record(ws, account, "DIVIDEND", "2026-01-07", amount="20", withholding="2", **dividend)
    record(ws, account, "DIVIDEND", "2026-01-31", amount="10", **dividend)
    record(ws, account, "DIVIDEND", "2026-02-01", amount="99", **dividend)
    record(ws, account, "DIVIDEND", "2026-01-08", listing_id=us, currency="USD", amount="3", withholding="0.3")
    response = ws.client.get(f"{API}/income", params={"from": "2026-01-07", "to": "2026-01-31"})
    body = assert_matches(response, "get", "/income", 200).json()
    columns = ("ticker", "market", "currency", "gross", "withholding", "net")
    assert [tuple(i[c] for c in columns) for i in body["items"]] == [
        ("DEMO", "SIC", "MXN", "30", "2", "28"), ("DEMO", "US", "USD", "3", "0.3", "2.7")]
    assert body["totals"] == [
        {"currency": "MXN", "gross": "30", "withholding": "2", "net": "28"},
        {"currency": "USD", "gross": "3", "withholding": "0.3", "net": "2.7"}]


def test_income_needs_a_valid_period(ws):
    response = ws.client.get(f"{API}/income", params={"from": "2026-02-01", "to": "2026-01-01"})
    assert (response.status_code, set(response.json()["fields"])) == (422, {"to"})


def test_nothing_crosses_between_workspaces(ws, other, account, listings):
    record(ws, account, "DIVIDEND", "2026-01-07", listing_id=listings[0], currency="MXN", amount="20")
    price(ws, listings[0], "2026-01-09", "120")
    rate(ws, "2026-01-09", "17.5")
    assert set(price(other, listings[0], "2026-01-09", "1").json()["fields"]) == {"listing_id"}
    assert other.client.get(f"{API}/prices").json() == []
    assert other.client.get(f"{API}/fx-rates").json() is None
    income = other.client.get(f"{API}/income", params={"from": "2026-01-01", "to": "2026-01-31"}).json()
    assert income["items"] == income["totals"] == []


@pytest.mark.parametrize("path", ["/prices", "/fx-rates", "/income?from=2026-01-01&to=2026-01-31"])
def test_requires_a_session(anonymous, path):
    assert anonymous.get(f"{API}{path}").status_code == 401


def test_banamex_and_bim_together(ws, account, listings):
    sic, us = listings
    price(ws, sic, "2026-04-16", "120")
    price(ws, us, "2026-04-16", "110")
    rate(ws, "2026-04-16", "17.5")
    alone = portfolio(ws, as_of="2026-04-30")
    assert (alone["total_mxn"], alone["fixed_income_mxn"], alone["contracts"]) == ("5050", "0", [])

    bim = bim_account(ws)
    record_contract(ws, prlv(bim))
    contract = record_contract(ws, cede(bim))
    body = assert_matches(
        ws.client.get(f"{API}/portfolio", params={"as_of": "2026-04-30"}), "get", "/portfolio", 200).json()
    assert (body["securities_mxn"], body["fixed_income_mxn"], body["cash_mxn"], body["total_mxn"]) == (
        "5050", "120000", "134737.09", "259787.09")
    # Lo de Banamex no cambia; el devengado se muestra y no se suma
    assert [body[k] for k in ("positions", "cost_mxn", "unrealized_gain_mxn")] == [
        alone[k] for k in ("positions", "cost_mxn", "unrealized_gain_mxn")]
    assert body["contracts"] == [{
        "contract_id": contract["id"], "account_id": bim, "product": "CEDE", "alias": "CEDE enero", "status": "active",
        "currency": "MXN", "principal": "120000", "value_mxn": "120000", "accrued_interest": "450",
        "maturity_date": "2027-01-15"}]

    only_bim = portfolio(ws, as_of="2026-04-16", account_id=bim)
    assert (only_bim["total_mxn"], only_bim["securities_mxn"], only_bim["complete"]) == ("254737.09", "0", True)
    only_banamex = portfolio(ws, as_of="2026-04-30", account_id=account)
    assert (only_banamex["total_mxn"], only_banamex["contracts"]) == ("5050", [])


def test_filtering_by_market_leaves_out_fixed_income(ws, listings):
    price(ws, listings[0], "2026-04-16", "120")
    record_contract(ws, cede(bim_account(ws)))
    body = portfolio(ws, as_of="2026-04-30", market="SIC")
    assert (body["total_mxn"], body["securities_mxn"], body["fixed_income_mxn"], body["cash_mxn"]) == (
        "1200", "1200", "0", "0")
    assert (body["contracts"], body["includes_cash"]) == ([], False)


def test_a_matured_contract_keeps_its_principal_until_it_is_paid(ws):
    record_contract(ws, prlv(bim_account(ws), ()))
    body = portfolio(ws, as_of="2026-04-30")
    [contract] = body["contracts"]
    assert (contract["status"], contract["principal"], contract["accrued_interest"]) == ("overdue", "100000", "0")
    assert body["total_mxn"] == "250000"
    assert portfolio(ws, as_of="2026-01-14")["contracts"] == []
