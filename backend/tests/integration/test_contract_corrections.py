"""Corregir pagos, contratación y condiciones sin perder el original (002, FR-008)."""

from tests.contracts_api import (
    bim_account,
    cede,
    confirm_contract,
    contracts,
    draft_contract,
    draft_terms,
    one,
    payments_of,
    prlv,
    record_contract,
    settle,
)
from tests.ledger_api import API, confirm


def correct(ws, original, **replacement):
    body = {"reason": "Error de captura", "replacement": replacement or None}
    return ws.client.post(f"{API}/transactions/{original['id']}/corrections", json=body)


def as_input(movement, **changes):
    amounts = {(leg["kind"], leg["category"]): leg["amount"].lstrip("-") for leg in movement["legs"]}
    names = {("CONTRACT", "principal"): "principal", ("CONTRACT", "opening"): "principal",
             ("CASH", "income"): "interest", ("CASH", "withholding"): "withholding"}
    found = {field: amounts[key] for key, field in names.items() if key in amounts}
    names = ("account_id", "type", "trade_date", "contract_id", "scheduled_date")
    base = {k: movement[k] for k in names if movement[k]}
    return base | found | changes


def test_correcting_a_payment(ws):
    contract = record_contract(ws, cede(bim_account(ws)))["id"]
    february = payments_of(ws, contract, "INTEREST")[-1]
    created = correct(ws, february, **as_input(february, interest="930.50"))
    effect = created.json()["effect"]["contracts"][0]
    assert (effect["interest"], effect["withholding"], created.json()["possible_duplicates"]) == ("0.5", "0", [])
    new = confirm(ws, created.json()["id"]).json()
    assert new["replaces_id"] == february["id"]
    reversal = next(t for t in ws.client.get(f"{API}/transactions").json()["items"] if t["type"] == "REVERSAL")
    assert (reversal["contract_id"], reversal["scheduled_date"]) == (contract, "2026-02-15")
    assert one(ws, contract)["schedule"][0]["paid"]["gross_difference"] == "0.5"


def test_correcting_the_principal_of_the_placement(ws):
    contract = record_contract(ws, cede(bim_account(ws)))["id"]
    placement = payments_of(ws, contract, "PLACEMENT")[0]
    created = correct(ws, placement, **as_input(placement, principal="110000"))
    assert created.status_code == 201, created.text
    confirm(ws, created.json()["id"])
    assert one(ws, contract)["initial_principal"] == "110000"
    # La fecha depende de las condiciones
    placement = payments_of(ws, contract, "PLACEMENT")[0]
    moved = correct(ws, placement, **as_input(placement, trade_date="2026-01-16"))
    assert set(moved.json()["fields"]) == {"trade_date"}


def test_only_a_start_can_become_a_start(ws):
    contract = record_contract(ws, cede(bim_account(ws)))["id"]
    payment = payments_of(ws, contract, "INTEREST")[0]
    body = {"account_id": payment["account_id"], "type": "PLACEMENT", "trade_date": "2026-01-15",
            "contract_id": contract, "principal": "1"}
    assert set(correct(ws, payment, **body).json()["fields"]) == {"type"}


def test_a_placement_with_payments_cannot_be_cancelled(ws):
    contract = record_contract(ws, cede(bim_account(ws)))["id"]
    placement = payments_of(ws, contract, "PLACEMENT")[0]
    response = correct(ws, placement)
    assert (response.status_code, response.json()["code"]) == (422, "payment_before_start")


def test_a_cancelled_contract_disappears_and_frees_its_name(ws):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account, ()))
    created = correct(ws, payments_of(ws, contract["id"], "PLACEMENT")[0])
    assert created.json()["effect"]["contracts"][0]["principal_after"] == "0"
    confirm(ws, created.json()["id"])
    assert contracts(ws) == []
    assert draft_terms(ws, contract).status_code == 404
    again = draft_contract(ws, prlv(account))
    assert again.json()["possible_duplicates"] == []
    assert settle(ws, again)["alias"] == "PRLV enero"
    # Sus movimientos se conservan
    items = ws.client.get(f"{API}/transactions", params={"contract_id": contract["id"]}).json()["items"]
    assert [t["type"] for t in items] == ["REVERSAL", "PLACEMENT"]


def test_changing_the_rate_does_not_touch_payments(ws):
    contract = record_contract(ws, cede(bim_account(ws)))
    before = payments_of(ws, contract["id"])
    changed = settle(ws, draft_terms(ws, contract, annual_rate="0.08"))
    assert payments_of(ws, contract["id"]) == before
    february = changed["schedule"][0]
    assert (february["estimate"]["gross"], february["paid"]["gross"], february["paid"]["gross_difference"]) == (
        "826.67", "930", "103.33")
    actions = [e["action"] for e in ws.client.get(f"{API}/audit-events").json()]
    assert "contract.terms" in actions


def test_a_date_with_a_payment_cannot_be_removed(ws):
    contract = record_contract(ws, cede(bim_account(ws)))
    dates = contract["terms"]["payment_dates"]
    response = draft_terms(ws, contract, payment_dates=dates[1:])
    assert set(response.json()["fields"]) == {"terms.payment_dates"}
    assert "15/02/2026" in response.json()["fields"]["terms.payment_dates"]
    # Una sin pago sí se puede mover
    moved = [*dates[:3], "2026-05-18", *dates[4:]]
    assert settle(ws, draft_terms(ws, contract, payment_dates=moved))["terms"]["payment_dates"] == moved


def test_changing_the_start_moves_the_placement(ws):
    contract = record_contract(ws, cede(bim_account(ws)))
    created = draft_terms(ws, contract, start_date="2026-01-16")
    assert created.status_code == 201, created.text
    settle(ws, created)
    placement = payments_of(ws, contract["id"], "PLACEMENT")[0]
    assert (placement["trade_date"], placement["replaces_id"] is not None) == ("2026-01-16", True)
    assert one(ws, contract["id"], as_of="2026-01-16")["principal"] == "120000"
    late = draft_terms(ws, contract, start_date="2026-02-16", payment_dates=["2026-03-15"])
    assert late.status_code == 422


def test_correcting_only_the_name(ws):
    account = bim_account(ws)
    contract = record_contract(ws, prlv(account))
    record_contract(ws, cede(account))
    assert set(draft_terms(ws, contract, alias="cede ENERO").json()["fields"]) == {"alias"}
    created = draft_terms(ws, contract, alias="PRLV 90 días", last4="Z999")
    effect = created.json()["effect"]
    assert (effect["cash"], effect["contracts"][0]["alias"]) == ([], "PRLV 90 días")
    changed = settle(ws, created)
    assert (changed["alias"], changed["masked_number"]) == ("PRLV 90 días", "••••Z999")
    assert confirm_contract(ws, created.json()["id"]).json() == changed


def test_a_reason_is_required(ws):
    contract = record_contract(ws, prlv(bim_account(ws)))
    assert set(draft_terms(ws, contract, reason="x").json()["fields"]) == {"reason"}
