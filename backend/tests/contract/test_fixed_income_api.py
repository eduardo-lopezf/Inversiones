"""Calendario, intereses, constancias y tasas contra api.yaml, y que nada cruce entre dos espacios (002)."""

import csv
import io
import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.contracts_api import bim_account, cede, certificate, get, prlv, record_contract
from tests.ledger_api import API

YEAR = {"from": "2026-01-01", "to": "2026-12-31"}
RATE = {"year": 2025, "rate": "0.005", "source": "Ley de Ingresos 2025"}


def test_the_calendar_shows_what_is_overdue_and_what_was_paid(ws):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account, ()))
    done = record_contract(ws, prlv(account, alias="Cobrado", terms={"annual_rate": "0.11"}))
    # Lo vencido aparece aunque quede fuera del periodo
    params = {"from": "2026-01-01", "to": "2026-01-31"}
    body = assert_matches(
        ws.client.get(f"{API}/payment-calendar", params=params), "get", "/payment-calendar", 200).json()
    assert (body["currency"], body["items"], body["missing"]) == ("MXN", [], [])
    assert [(i["contract_id"], i["scheduled_date"], i["status"]) for i in body["overdue"]] == [
        (contract["id"], "2026-04-16", "overdue")]
    assert body["totals"] == {"principal": "100000", "gross": "2527.78", "withholding": "224.38", "net": "2303.4"}

    body = assert_matches(
        ws.client.get(f"{API}/payment-calendar", params=YEAR), "get", "/payment-calendar", 200).json()
    assert [(i["alias"], i["status"]) for i in body["items"]] == [(done["alias"], "paid")]
    assert len(body["overdue"]) == 1


def test_interest_by_year_and_contract(ws):
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    record_contract(ws, cede(account))
    body = assert_matches(ws.client.get(f"{API}/interest", params=YEAR), "get", "/interest", 200).json()
    total = {"gross": "5227.78", "withholding": "490.69", "net": "4737.09"}
    assert (body["total"], body["years"], body["currency"]) == (total, [{"year": 2026, **total}], "MXN")
    assert [(i["alias"], i["product"], i["year"], i["gross"], i["withholding"]) for i in body["items"]] == [
        ("CEDE enero", "CEDE", 2026, "2700", "266.31"), ("PRLV enero", "PRLV", 2026, "2527.78", "224.38")]


def test_the_export_has_one_row_per_payment_and_no_formulas(ws):
    account = bim_account(ws, alias="+BIM")
    record_contract(ws, cede(account, alias="=1+1"))
    response = ws.client.get(f"{API}/interest/export", params={"from": "2026-02-01", "to": "2026-03-31"})
    assert_matches(response, "get", "/interest/export", 200)
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.text.removeprefix("\ufeff"))))
    assert [(r["fecha_pago"], r["bruto"], r["retencion"], r["neto"], r["moneda"]) for r in rows] == [
        ("2026-02-15", "930", "91.73", "838.27", "MXN"), ("2026-03-15", "840", "82.85", "757.15", "MXN")]
    assert {(r["contrato"], r["cuenta"]) for r in rows} == {("'=1+1", "'+BIM")}


@pytest.mark.parametrize("path", ["/payment-calendar", "/interest", "/interest/export"])
def test_the_period_must_be_in_order(ws, path):
    response = ws.client.get(f"{API}{path}", params={"from": "2026-02-01", "to": "2026-01-31"})
    assert_matches(response, "get", path, 422)
    assert set(response.json()["fields"]) == {"to"}


def test_a_certificate_is_compared_with_what_was_recorded(ws):
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    record_contract(ws, cede(account))
    saved = assert_matches(certificate(ws, account), "post", "/tax-certificates", 201).json()
    assert (saved["recorded_interest"], saved["recorded_withholding"]) == ("5227.78", "490.69")
    assert (saved["interest_difference"], saved["withholding_difference"]) == ("0", "9.31")
    assert (saved["currency"], saved["history_complete"]) == ("MXN", True)
    listed = ws.client.get(f"{API}/tax-certificates")
    assert assert_matches(listed, "get", "/tax-certificates", 200).json() == [saved]


@pytest.mark.parametrize(("change", "field"), [
    ({"account_id": str(uuid.uuid4())}, "account_id"), ({"year": 1999}, "year"), ({"year": 2100}, "year"),
    ({"currency": "USD"}, "currency"), ({"nominal_interest": "-1"}, "nominal_interest"),
    ({"nominal_interest": "1.001"}, "nominal_interest"), ({"withholding": "-1"}, "withholding"),
    ({"evidence_id": str(uuid.uuid4())}, "evidence_id"), ({"note": "x"}, "note"),
])
def test_a_certificate_rejects(ws, change, field):
    response = certificate(ws, bim_account(ws), **change)
    assert_matches(response, "post", "/tax-certificates", 422)
    assert set(response.json()["fields"]) == {field}


def test_rates_are_listed_and_added(ws):
    listed = assert_matches(ws.client.get(f"{API}/withholding-rates"), "get", "/withholding-rates", 200).json()
    assert [(r["year"], r["rate"], r["country"], r["shared"]) for r in listed] == [
        (2027, "0.0068", "MX", True), (2026, "0.009", "MX", True)]
    added = assert_matches(
        ws.client.post(f"{API}/withholding-rates", json=RATE), "post", "/withholding-rates", 201).json()
    assert added == {**RATE, "country": "MX", "shared": False}
    assert added in ws.client.get(f"{API}/withholding-rates").json()


@pytest.mark.parametrize(("change", "field"), [
    ({"rate": "1.5"}, "rate"), ({"rate": 0.5}, "rate"), ({"year": 1999}, "year"), ({"source": " "}, "source"),
    ({"country": "US"}, "country"),
])
def test_a_rate_rejects(ws, change, field):
    response = ws.client.post(f"{API}/withholding-rates", json=RATE | change)
    assert_matches(response, "post", "/withholding-rates", 422)
    assert set(response.json()["fields"]) == {field}


def test_nothing_crosses_between_workspaces(ws, other):
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    record_contract(ws, prlv(account, (), alias="Vencido", terms={"annual_rate": "0.11"}))
    assert certificate(ws, account).status_code == 201
    assert ws.client.post(f"{API}/withholding-rates", json=RATE).status_code == 201

    calendar = get(other, "/payment-calendar", **YEAR)
    assert calendar["overdue"] == calendar["items"] == []
    interest = get(other, "/interest", **YEAR)
    assert interest["items"] == interest["years"] == []
    assert interest["total"] == {"gross": "0", "withholding": "0", "net": "0"}
    assert len(other.client.get(f"{API}/interest/export", params=YEAR).text.splitlines()) == 1
    assert get(other, "/tax-certificates") == []
    assert {r["year"] for r in get(other, "/withholding-rates")} == {2026, 2027}
    assert set(certificate(other, account).json()["fields"]) == {"account_id"}


@pytest.mark.parametrize("path", ["/payment-calendar", "/interest", "/interest/export", "/tax-certificates",
                                  "/withholding-rates"])
def test_requires_a_session(anonymous, path):
    assert anonymous.get(f"{API}{path}", params=YEAR).status_code == 401
