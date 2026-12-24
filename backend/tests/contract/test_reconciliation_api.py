import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.contracts_api import bim_account, cede, prlv, record_contract
from tests.files import evidence, unique, upload
from tests.ledger_api import API, audited, create_account, create_listing, record


@pytest.fixture
def account(ws):
    return create_account(ws)


@pytest.fixture
def listing(ws, account):
    listing = create_listing(ws, "DEMO")
    record(ws, account, "OPENING", "2026-01-02", listing_id=listing, quantity="24", currency="MXN", amount="5787.10")
    return listing


@pytest.fixture
def body(account, listing):
    return {"account_id": account, "as_of": "2026-01-09", "securities": [{"listing_id": listing, "quantity": "24"}],
            "cash": [{"currency": "MXN", "total": "5805.10", "available": "5787.10"}]}


def post(ws, body):
    return ws.client.post(f"{API}/reconciliations", json=body)


def test_create_list_and_recalculate(ws, body):
    proof = evidence(ws)
    created = assert_matches(post(ws, {**body, "evidence_id": proof}), "post", "/reconciliations", 201).json()
    assert (created["status"], created["evidence_id"]) == ("differences", proof)
    assert [(i["label"], i["observed"], i["calculated"], i["difference"]) for i in created["items"]] == [
        ("DEMO (SIC)", "24", "24", "0"),
        ("Efectivo total MXN", "5805.1", "5787.1", "18"),
        ("Efectivo disponible MXN", "5787.1", "5787.1", "0"),
    ]
    listed = assert_matches(ws.client.get(f"{API}/reconciliations"), "get", "/reconciliations", 200).json()
    assert listed == [created]
    again = ws.client.post(f"{API}/reconciliations/{created['id']}/recalculate")
    assert assert_matches(again, "post", "/reconciliations/{id}/recalculate", 200).json() == created


@pytest.mark.parametrize(
    ("change", "field"),
    [({"as_of": "2999-01-01"}, "as_of"), ({"securities": [], "cash": []}, "securities"),
     ({"account_id": str(uuid.uuid4())}, "account_id"), ({"evidence_id": str(uuid.uuid4())}, "evidence_id"),
     ({"cash": [{"currency": "MXN", "total": "1.001"}]}, "cash.0.total"),
     ({"cash": [{"currency": "MXN", "available": "1"}]}, "cash.0.total"),
     ({"cash": [{"currency": "MXN", "total": "1"}] * 2}, "cash"),
     ({"securities": [{"listing_id": str(uuid.uuid4()), "quantity": "1"}]}, "securities.0.listing_id"),
     ({"status": "balanced"}, "status")],
)
def test_validation(ws, body, change, field):
    response = post(ws, {**body, **change})
    assert (response.status_code, set(response.json()["fields"])) == (422, {field})


def test_quantities_cannot_be_negative_nor_repeated(ws, body):
    security = body["securities"][0]
    negative = post(ws, {**body, "securities": [{**security, "quantity": "-1"}]})
    assert set(negative.json()["fields"]) == {"securities.0.quantity"}
    assert set(post(ws, {**body, "securities": [security] * 2}).json()["fields"]) == {"securities"}


def test_evidence_endpoints(ws):
    created = assert_matches(upload(ws, unique()), "post", "/evidence", 201).json()
    assert set(created) == {"id", "media_type", "size_bytes", "original_name"}
    assert_matches(ws.client.get(f"{API}/evidence/{created['id']}"), "get", "/evidence/{id}", 200)
    assert_matches(upload(ws, b"nada"), "post", "/evidence", 415)
    assert ws.client.post(f"{API}/evidence").status_code == 422


def test_nothing_crosses_between_workspaces(ws, other, body):
    created = post(ws, body).json()
    assert other.client.get(f"{API}/reconciliations").json() == []
    assert other.client.post(f"{API}/reconciliations/{created['id']}/recalculate").status_code == 404
    assert set(post(other, body).json()["fields"]) == {"account_id", "securities.0.listing_id"}
    own = {**body, "account_id": create_account(other)}
    assert set(post(other, own).json()["fields"]) == {"securities.0.listing_id"}
    foreign = {**own, "securities": [], "evidence_id": evidence(ws)}
    assert set(post(other, foreign).json()["fields"]) == {"evidence_id"}


def test_a_session_is_required(anonymous, body):
    assert anonymous.get(f"{API}/reconciliations").status_code == 401
    assert anonymous.post(f"{API}/reconciliations", json=body).status_code == 401
    assert anonymous.get(f"{API}/evidence/{uuid.uuid4()}").status_code == 401
    assert anonymous.post(f"{API}/evidence", files={"file": ("a.png", unique())}).status_code == 401


def test_reconciling_is_audited_without_amounts(ws, body):
    created = post(ws, body).json()
    ws.client.post(f"{API}/reconciliations/{created['id']}/recalculate")
    response = ws.client.get(f"{API}/audit-events")
    assert {"reconciliation.create", "reconciliation.recalculate"} <= {e["action"] for e in response.json()}
    assert "5805" not in audited(ws)


# Contratos (002)


@pytest.fixture
def bim(ws):
    return bim_account(ws)


@pytest.fixture
def contract(ws, bim):
    return record_contract(ws, cede(bim))["id"]


def observed(account, contract, **changes):
    return {"account_id": account, "as_of": "2026-04-15", "securities": [],
            "cash": [{"currency": "MXN", "total": "132433.69"}],
            "contracts": [{"contract_id": contract, "principal": "120000"}]} | changes


def test_contracts_are_compared(ws, bim, contract):
    unknown = [{"reference": " Folio 99 ", "currency": "MXN", "principal": "50000"}]
    response = post(ws, observed(bim, contract, unknown_contracts=unknown))
    created = assert_matches(response, "post", "/reconciliations", 201).json()
    assert created["status"] == "differences"
    assert [(i["kind"], i["contract_id"], i["label"], i["difference"]) for i in created["items"]] == [
        ("CONTRACT", contract, "CEDE enero", "0"),
        ("CONTRACT_UNKNOWN", None, "Sin registrar: Folio 99", "50000"),
        ("CASH_TOTAL", None, "Efectivo total MXN", "0"),
    ]
    assert_matches(ws.client.get(f"{API}/reconciliations"), "get", "/reconciliations", 200)


def test_only_contracts_are_enough(ws, bim, contract):
    assert post(ws, observed(bim, contract, cash=[])).status_code == 201


@pytest.mark.parametrize(
    ("change", "field"),
    [({"contracts": [{"contract_id": str(uuid.uuid4()), "principal": "1"}]}, "contracts.0.contract_id"),
     ({"unknown_contracts": [{"reference": " ", "currency": "MXN", "principal": "1"}]},
      "unknown_contracts.0.reference"),
     ({"unknown_contracts": [{"reference": "x" * 61, "currency": "MXN", "principal": "1"}]},
      "unknown_contracts.0.reference"),
     ({"unknown_contracts": [{"reference": "A", "currency": "MXN", "principal": "0"}]},
      "unknown_contracts.0.principal"),
     ({"unknown_contracts": [{"reference": "A", "currency": "USD", "principal": "1"}]}, "unknown_contracts.0.currency"),
     ({"unknown_contracts": [{"reference": r, "currency": "MXN", "principal": "1"} for r in ("a1", "A1")]},
      "unknown_contracts")],
)
def test_contract_validation(ws, bim, contract, change, field):
    response = post(ws, observed(bim, contract, **change))
    assert (response.status_code, set(response.json()["fields"])) == (422, {field})


def test_a_contract_is_captured_once_with_a_valid_principal(ws, bim, contract):
    def fields(*principals):
        captured = [{"contract_id": contract, "principal": p} for p in principals]
        return set(post(ws, observed(bim, contract, contracts=captured)).json()["fields"])

    assert fields("1", "1") == {"contracts"}
    assert fields("-1") == fields("1.001") == {"contracts.0.principal"}


def test_a_contract_of_another_account_or_workspace_is_unknown(ws, other, bim, contract):
    second = bim_account(ws, "Otra")
    assert set(post(ws, observed(second, contract)).json()["fields"]) == {"contracts.0.contract_id"}
    theirs = bim_account(other)
    record_contract(other, prlv(theirs))
    assert set(post(other, observed(theirs, contract)).json()["fields"]) == {"contracts.0.contract_id"}
