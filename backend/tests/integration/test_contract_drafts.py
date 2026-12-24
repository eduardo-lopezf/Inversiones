"""Registro de contratos con el caso de 002/quickstart.md."""

from decimal import Decimal as D

from tests.contracts_api import (
    CEDE_PAID,
    PRLV_PAID,
    bim_account,
    cede,
    confirm_contract,
    contracts,
    draft_contract,
    interest,
    one,
    payments_of,
    prlv,
    record_contract,
)
from tests.files import evidence
from tests.ledger_api import API, confirm, draft, record


def cash(ws, as_of=None):
    portfolio = ws.client.get(f"{API}/portfolio", params={"as_of": as_of} if as_of else {}).json()
    return portfolio["cash"][0]["total"]


def by_date(contract):
    return {i["scheduled_date"]: i for i in contract["schedule"]}


def test_the_reference_case(ws):
    account = bim_account(ws)
    created = draft_contract(ws, prlv(account)).json()
    assert created["effect"] == {
        "positions": [], "cash": [{"currency": "MXN", "total_before": "250000", "total_after": "252303.4"}],
        "contracts": [{"contract_id": None, "alias": "PRLV enero", "currency": "MXN", "principal_before": "0",
                       "principal_after": "0", "interest": "2527.78", "withholding": "224.38"}],
    }
    assert created["warnings"] == created["possible_duplicates"] == []
    done = confirm_contract(ws, created["id"]).json()
    record_contract(ws, cede(account))

    balances = {"2026-01-15": "30000", "2026-02-15": "30838.27", "2026-03-15": "31595.42", "2026-04-15": "32433.69",
                "2026-04-16": "134737.09"}
    assert {day: cash(ws, day) for day in balances} == balances

    contract = contracts(ws, as_of="2026-04-30", status="active")[0]
    assert (contract["principal"], contract["initial_principal"], contract["accrued_interest"]) == (
        "120000", "120000", "450")
    assert (contract["maturity_date"], contract["history_complete"]) == ("2027-01-15", True)
    assert D(cash(ws)) + D(contract["principal"]) == D("254737.09")
    march = by_date(contract)["2026-03-15"]
    assert (march["status"], march["estimate"]) == ("paid", {"gross": "840", "withholding": "82.85", "net": "757.15"})
    assert march["paid"] == {"paid_on": "2026-03-15", "principal": "0", "gross": "840", "withholding": "82.85",
                             "net": "757.15", "gross_difference": "0", "withholding_difference": "0"}

    finished = one(ws, done["id"])
    assert (finished["status"], finished["principal"], finished["accrued_interest"]) == ("finished", "0", "0")
    assert by_date(finished)["2026-04-16"]["paid"]["principal"] == "100000"


def test_a_year_of_payments_is_all_or_nothing(ws):
    account = bim_account(ws)
    created = draft_contract(ws, prlv(account)).json()
    # Entre la vista previa y la confirmación aparece otro contrato con ese nombre
    record_contract(ws, cede(account, alias="PRLV enero"))
    before = ws.client.get(f"{API}/transactions").json()
    rejected = confirm_contract(ws, created["id"])
    assert (rejected.status_code, set(rejected.json()["fields"])) == (422, {"alias"})
    assert ws.client.get(f"{API}/transactions").json() == before
    assert len(contracts(ws)) == 1

    too_much = [PRLV_PAID, {"type": "REDEMPTION", "trade_date": "2026-04-17", "principal": "0.01"}]
    response = draft_contract(ws, prlv(account, too_much, alias="Otro"))
    assert (response.status_code, response.json()["code"]) == (422, "insufficient_principal")


def test_confirming_twice_records_once(ws):
    created = draft_contract(ws, cede(bim_account(ws))).json()["id"]
    first, second = confirm_contract(ws, created), confirm_contract(ws, created)
    assert first.json() == second.json() and first.status_code == 200
    assert len(payments_of(ws, first.json()["id"])) == 4


def test_each_draft_is_confirmed_by_its_own_route(ws):
    account = bim_account(ws)
    contract = draft_contract(ws, prlv(account)).json()["id"]
    movement = draft(ws, account, "DEPOSIT", currency="MXN", amount="1").json()["id"]
    assert confirm(ws, contract).status_code == confirm_contract(ws, movement).status_code == 404
    assert ws.client.delete(f"{API}/transaction-drafts/{contract}").status_code == 204
    assert confirm_contract(ws, contract).json()["code"] == "draft_discarded"


def test_a_repeated_contract_warns(ws):
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    again = draft_contract(ws, prlv(account, alias="Otro nombre")).json()
    assert len(again["possible_duplicates"]) == 1
    assert confirm_contract(ws, again["id"]).json()["code"] == "possible_duplicate"
    assert confirm_contract(ws, again["id"], accept_duplicates=True).status_code == 200
    assert draft_contract(ws, prlv(account, alias="Tercero", terms={"annual_rate": "0.11"}, payments=())).json()[
        "possible_duplicates"] == []


def test_the_name_is_unique_in_the_account(ws):
    account = bim_account(ws)
    record_contract(ws, prlv(account))
    response = draft_contract(ws, cede(account, alias="prlv ENERO"))
    assert set(response.json()["fields"]) == {"alias"}
    assert draft_contract(ws, cede(bim_account(ws, "Otra"), alias="PRLV enero")).status_code == 201


def test_a_payment_recorded_on_its_own(ws):
    account = bim_account(ws)
    contract = record_contract(ws, cede(account, CEDE_PAID[:1]))
    fields = {"contract_id": contract["id"], "scheduled_date": "2026-03-15", "interest": "841", "withholding": "82.85"}
    created = draft(ws, account, "INTEREST", "2026-03-17", **fields)
    assert created.json()["effect"]["contracts"] == [{
        "contract_id": contract["id"], "alias": "CEDE enero", "currency": "MXN", "principal_before": "120000",
        "principal_after": "120000", "interest": "841", "withholding": "82.85"}]
    recorded = confirm(ws, created.json()["id"]).json()
    assert (recorded["contract_alias"], recorded["scheduled_date"]) == ("CEDE enero", "2026-03-15")
    march = by_date(one(ws, contract["id"]))["2026-03-15"]
    assert (march["paid"]["paid_on"], march["paid"]["gross_difference"]) == ("2026-03-17", "1")

    # Igual, y también otro importe para la misma fecha programada
    assert draft(ws, account, "INTEREST", "2026-03-17", **fields).json()["possible_duplicates"] == [recorded["id"]]
    other_day = draft(ws, account, "INTEREST", "2026-03-18", **fields | {"interest": "5", "withholding": "0"})
    assert other_day.json()["possible_duplicates"] == [recorded["id"]]
    # Un pago fuera del calendario no es un duplicado
    fields = {"contract_id": contract["id"], "interest": "5"}
    assert draft(ws, account, "INTEREST", "2026-03-18", **fields).json()["possible_duplicates"] == []


def test_two_payments_for_one_date_in_the_same_capture_warn(ws):
    body = cede(bim_account(ws), [*CEDE_PAID, interest("2026-04-16", "1", "0", "2026-04-15")])
    assert ["15/04/2026" in w for w in draft_contract(ws, body).json()["warnings"]] == [True]


def test_a_contract_cannot_start_as_a_loose_movement(ws):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account))["id"]
    for type_ in ("PLACEMENT", "OPENING"):
        response = draft(ws, account, type_, "2026-01-15", contract_id=contract, principal="1")
        assert (response.status_code, set(response.json()["fields"])) == (422, {"type"})
    second = bim_account(ws, "Otra")
    response = draft(ws, second, "INTEREST", "2026-04-16", contract_id=contract, interest="1")
    assert set(response.json()["fields"]) == {"contract_id"}


def test_paying_before_the_start_or_too_much(ws):
    account = bim_account(ws)
    contract = record_contract(ws, cede(account))["id"]
    early = draft(ws, account, "INTEREST", "2026-01-14", contract_id=contract, interest="1")
    assert (early.status_code, early.json()["code"]) == (422, "payment_before_start")
    much = draft(ws, account, "REDEMPTION", "2026-05-01", contract_id=contract, principal="120000.01")
    assert much.json()["code"] == "insufficient_principal"
    assert "120000.01" in much.json()["detail"] and "CEDE enero" in much.json()["detail"]


def test_not_enough_cash_only_warns(ws):
    created = draft_contract(ws, prlv(bim_account(ws, deposit="50000"), ())).json()
    assert any("negativo" in w for w in created["warnings"])
    assert confirm_contract(ws, created["id"]).status_code == 200


def test_a_contract_that_had_already_started(ws):
    account = bim_account(ws, deposit=None)
    created = draft_contract(ws, cede(account, CEDE_PAID[1:2], opening_date="2026-02-28")).json()
    assert created["effect"]["cash"] == [{"currency": "MXN", "total_before": "0", "total_after": "757.15"}]
    contract = confirm_contract(ws, created["id"]).json()
    assert contract["history_complete"] is False
    items = by_date(contract)
    assert (items["2026-02-15"]["status"], items["2026-02-15"]["estimate"]) == ("before_opening", None)
    assert items["2026-03-15"]["paid"]["gross_difference"] == "0"
    late = draft(ws, account, "INTEREST", "2026-03-01", contract_id=contract["id"], interest="1",
                 scheduled_date="2026-02-15")
    assert set(late.json()["fields"]) == {"scheduled_date"}
    # Un saldo inicial en efectivo es otra cosa y sigue siendo posible
    assert draft(ws, account, "OPENING", "2026-02-28", currency="MXN", amount="10").status_code == 201


def test_an_overdue_contract_waits_for_its_payment(ws):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account, ()))
    assert (contract["status"], contract["principal"]) == ("overdue", "100000")
    only_interest = {k: v for k, v in PRLV_PAID.items() if k not in ("type", "trade_date", "principal")}
    record(ws, account, "INTEREST", "2026-04-16", contract_id=contract["id"], **only_interest)
    contract = one(ws, contract["id"])
    item = contract["schedule"][0]
    assert (contract["status"], item["status"], item["principal"], item["paid"]["gross"]) == (
        "overdue", "overdue", "100000", "2527.78")


def test_everything_returned_early(ws):
    account = bim_account(ws)
    contract = record_contract(ws, cede(account, CEDE_PAID[:1]))["id"]
    record(ws, account, "REDEMPTION", "2026-02-25", contract_id=contract, principal="120000", interest="300")
    found = one(ws, contract)
    assert found["status"] == "finished"
    assert {i["status"] for i in found["schedule"]} == {"paid", "cancelled"}


def test_evidence_is_linked_to_every_movement(ws):
    uploaded = evidence(ws)
    contract = record_contract(ws, cede(bim_account(ws), evidence_ids=[uploaded], note="Del portal"))["id"]
    movements = payments_of(ws, contract)
    assert [t["evidence_ids"] for t in movements] == [[uploaded]] * 4
    assert [t["note"] for t in movements if t["type"] == "PLACEMENT"] == ["Del portal"]


def test_a_backdated_contract_reopens_reconciliations(ws):
    account = bim_account(ws)
    body = {"account_id": account, "as_of": "2026-01-31", "securities": [],
            "cash": [{"currency": "MXN", "total": "250000"}]}
    assert ws.client.post(f"{API}/reconciliations", json=body).json()["status"] == "balanced"
    contract = record_contract(ws, prlv(account))
    assert ws.client.get(f"{API}/reconciliations").json()[0]["status"] == "needs_review"
    events = ws.client.get(f"{API}/audit-events").json()
    assert ("contract.create", contract["id"]) in {(e["action"], e["target"]) for e in events}
