"""Rutas de contratos contra api.yaml, y que nada cruce entre dos espacios (002, FR-019 y SC-006)."""

import uuid
from decimal import Decimal

import pytest

from app.fixed_income import rates
from app.identity.context import Context
from tests.contract_schema import assert_matches
from tests.contracts_api import (
    bim_account,
    cede,
    confirm_contract,
    contracts,
    draft_contract,
    draft_terms,
    prlv,
    record_contract,
)
from tests.ledger_api import API, draft, record

SCHEDULE = {"product": "CEDE", "currency": "MXN", "principal": "120000", "annual_rate": "0.09",
            "start_date": "2026-01-15", "maturity_date": "2027-01-15"}


def schedule(ws, **changes):
    body = {k: v for k, v in (SCHEDULE | changes).items() if v is not None}
    return ws.client.post(f"{API}/contract-schedule", json=body)


def fields(response):
    assert response.status_code == 422, response.text
    return set(response.json()["fields"])


def test_a_contract_from_draft_to_list(ws):
    account = bim_account(ws)
    created = assert_matches(draft_contract(ws, cede(account, last4="A1b2")), "post", "/contract-drafts", 201).json()
    assert contracts(ws) == []
    path = "/contract-drafts/{id}/confirm"
    contract = assert_matches(confirm_contract(ws, created["id"]), "post", path, 200).json()
    assert contract["masked_number"] == "••••A1b2"
    listed = assert_matches(ws.client.get(f"{API}/contracts"), "get", "/contracts", 200).json()
    assert [c["id"] for c in listed] == [contract["id"]]

    terms = assert_matches(draft_terms(ws, contract, annual_rate="0.08"), "post", "/contracts/{id}/terms-drafts", 201)
    changed = assert_matches(confirm_contract(ws, terms.json()["id"]), "post", path, 200).json()
    assert changed["terms"]["annual_rate"] == "0.08"

    movements = ws.client.get(f"{API}/transactions", params={"contract_id": contract["id"]})
    assert_matches(movements, "get", "/transactions", 200)
    assert {(t["contract_id"], t["contract_alias"]) for t in movements.json()["items"]} == {
        (contract["id"], "CEDE enero")}
    assert len(movements.json()["items"]) == 4


def test_the_schedule_is_proposed_without_saving_anything(ws):
    body = assert_matches(schedule(ws), "post", "/contract-schedule", 200).json()
    assert (len(body["items"]), body["currency"], body["missing"]) == (12, "MXN", [])
    assert body["items"][0]["estimate"] == {"gross": "930", "withholding": "91.73", "net": "838.27"}
    assert contracts(ws) == []


def test_the_schedule_uses_the_given_dates_and_names_missing_years(ws):
    body = schedule(ws, start_date="2025-10-15", maturity_date="2026-01-20", payment_dates=["2025-12-15", "2026-01-20"])
    assert [i["scheduled_date"] for i in body.json()["items"]] == ["2025-12-15", "2026-01-20"]
    assert (body.json()["missing"], body.json()["items"][0]["estimate"]["withholding"]) == (["2025"], None)


@pytest.mark.parametrize(("changes", "field"), [
    ({"principal": "0"}, "principal"), ({"principal": "1.001"}, "principal"), ({"annual_rate": "10"}, "annual_rate"),
    ({"annual_rate": "0"}, "annual_rate"), ({"maturity_date": "2026-01-15"}, "maturity_date"),
    ({"maturity_date": "2040-01-15"}, "payment_dates"), ({"currency": "USD"}, "currency"),
    ({"product": "OTRO"}, "product"), ({"interest_basis": 364}, "interest_basis"),
    ({"opening_date": "2026-01-15"}, "opening_date"), ({"payment_dates": ["2026-02-15"]}, "payment_dates"),
])
def test_the_schedule_rejects(ws, changes, field):
    assert fields(schedule(ws, **changes)) == {field}


@pytest.mark.parametrize(("changes", "field"), [
    ({"terms": {"payment_dates": ["2026-04-16", "2026-05-16"]}}, "terms.payment_dates"),
    ({"terms": {"payment_dates": ["2026-01-15"]}}, "terms.payment_dates"),
    ({"terms": {"payment_dates": []}}, "terms.payment_dates"),
    ({"terms": {"annual_rate": "1.01"}}, "terms.annual_rate"),
    ({"terms": {"start_date": "2100-01-01", "payment_dates": ["2100-04-01"]}, "payments": ()}, "terms.start_date"),
    ({"principal": "-1", "payments": ()}, "principal"), ({"alias": "  "}, "alias"), ({"last4": "12345"}, "last4"),
    ({"account_id": str(uuid.uuid4())}, "account_id"), ({"evidence_ids": [str(uuid.uuid4())]}, "evidence_ids"),
    ({"payments": [{"type": "INTEREST", "trade_date": "2026-04-16"}]}, "payments.0.interest"),
    ({"payments": [{"type": "INTEREST", "trade_date": "2099-04-16", "interest": "1"}]}, "payments.0.trade_date"),
    ({"payments": [{"type": "INTEREST", "trade_date": "2026-04-16", "interest": "1", "withholding": "2"}]},
     "payments.0.withholding"),
    ({"payments": [{"type": "INTEREST", "trade_date": "2026-04-16", "interest": "1", "scheduled_date": "2026-04-15"}]},
     "payments.0.scheduled_date"),
    ({"opening_date": "2026-01-15", "payments": ()}, "opening_date"),
    ({"opening_date": "2026-04-16", "payments": ()}, "opening_date"),
])
def test_a_contract_rejects(ws, changes, field):
    account = bim_account(ws)
    assert fields(draft_contract(ws, prlv(account, **changes))) == {field}


def test_the_dates_must_be_in_order(ws):
    dates = ["2026-03-15", "2026-02-15", "2027-01-15"]
    assert fields(draft_contract(ws, cede(bim_account(ws), (), terms={"payment_dates": dates}))) == {
        "terms.payment_dates"}


def test_nothing_crosses_between_workspaces(ws, other):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account))
    theirs = bim_account(other)
    pending = draft_contract(ws, cede(account)).json()["id"]

    assert contracts(other) == contracts(other, account_id=account) == []
    assert fields(draft_contract(other, prlv(account))) == {"account_id"}
    assert_matches(draft_terms(other, contract), "post", "/contracts/{id}/terms-drafts", 404)
    assert_matches(confirm_contract(other, pending), "post", "/contract-drafts/{id}/confirm", 404)
    assert other.client.get(f"{API}/transactions", params={"contract_id": contract["id"]}).json()["items"] == []
    payment = {"contract_id": contract["id"], "interest": "1"}
    assert fields(draft(other, theirs, "INTEREST", "2026-04-16", **payment)) == {"contract_id"}
    # Las estimaciones usan solo las tasas propias y las compartidas
    rates.record(Context(ws.user_id, ws.id), 2026, Decimal("0.5"), "Prueba")
    assert schedule(other).json()["items"][0]["estimate"]["withholding"] == "91.73"
    assert schedule(ws).json()["items"][0]["estimate"]["withholding"] == "5095.89"


def test_requires_a_session(ws, anonymous):
    assert anonymous.get(f"{API}/contracts").status_code == 401
    assert anonymous.post(f"{API}/contract-schedule", json=SCHEDULE).status_code == 401


def test_filters(ws):
    account, second = bim_account(ws), bim_account(ws, "Otra")
    done = record_contract(ws, prlv(account))["id"]
    active = record_contract(ws, cede(second))["id"]
    assert [c["id"] for c in contracts(ws, account_id=account)] == [done]
    assert [c["id"] for c in contracts(ws, status="active", as_of="2026-04-30")] == [active]
    assert [c["id"] for c in contracts(ws, status="finished")] == [done]
    assert contracts(ws, as_of="2026-01-14") == []
    record(ws, account, "DEPOSIT", "2026-05-01", currency="MXN", amount="1")
    export = ws.client.get(f"{API}/transactions/export", params={"contract_id": done}).text
    assert "PRLV enero" in export and "DEPOSIT" not in export
