import uuid

import pytest

from tests.contract_schema import assert_matches
from tests.files import evidence, unique, upload
from tests.ledger_api import API, create_account, create_listing, record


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
    assert "5805" not in response.text
