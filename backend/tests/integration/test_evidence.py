import hashlib

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.core.database import workspace_tx
from tests.files import API, JPEG, PDF, PNG, evidence, unique, upload
from tests.ledger_api import confirm, create_account, draft, record


@pytest.mark.parametrize(
    ("content", "media_type"), [(PNG, "image/png"), (JPEG, "image/jpeg"), (PDF, "application/pdf")]
)
def test_the_type_comes_from_the_content(ws, content, media_type):
    content = unique(content)
    response = upload(ws, content, declared="text/html")
    assert (response.status_code, response.json()["media_type"]) == (201, media_type)
    download = ws.client.get(f"{API}/evidence/{response.json()['id']}")
    assert download.content == content
    assert download.headers["content-type"] == media_type
    assert download.headers["content-disposition"].startswith("attachment")
    assert download.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("content", [b"", b"<html><script>alert(1)</script>", b"GIF89a", b"<svg/>", b"MZ" + PNG])
def test_other_types_are_rejected_even_if_they_claim_to_be_images(ws, content):
    response = upload(ws, content)
    assert (response.status_code, response.json()["code"]) == (415, "unsupported_file")


def test_size_limit(ws):
    limit = 10 * 1024 * 1024
    assert upload(ws, PNG.ljust(limit, b"\0")).status_code == 201
    over = upload(ws, PNG.ljust(limit + 1, b"\0"))
    assert (over.status_code, over.json()["code"]) == (413, "file_too_large")
    assert upload(ws, PNG.ljust(limit + 1024 * 1024, b"\0")).status_code == 413


def test_bodies_without_a_declared_size_are_rejected(ws):
    response = ws.client.post(f"{API}/evidence", content=iter([b"x"]), headers={"Content-Type": "multipart/form-data"})
    assert response.status_code == 411


@pytest.mark.parametrize(
    "name", ["../../etc/passwd", "..\\..\\x.png", 'a"\r\nX-Malo: 1.png', "\x00.png", "á" * 400 + ".png", ".."]
)
def test_a_malicious_name_never_reaches_the_disk_nor_the_headers(ws, name):
    content = unique()
    response = upload(ws, content, name=name)
    assert response.status_code == 201, response.text
    saved = response.json()["original_name"]
    assert 0 < len(saved) <= 120 and not set(saved) & set('/\\\r\n\0') and saved != ".."
    path = settings().evidence_dir / str(ws.id) / hashlib.sha256(content).hexdigest()
    assert path.read_bytes() == content
    assert "x-malo" not in ws.client.get(f"{API}/evidence/{response.json()['id']}").headers


def test_the_same_file_is_stored_once(ws):
    content = unique()
    assert upload(ws, content).json()["id"] == upload(ws, content, name="otra.png").json()["id"]
    assert len(list((settings().evidence_dir / str(ws.id)).iterdir())) == 1


def test_evidence_is_isolated(ws, other):
    content = unique()
    mine, theirs = upload(ws, content).json()["id"], upload(other, content).json()["id"]
    assert mine != theirs
    assert other.client.get(f"{API}/evidence/{mine}").status_code == 404
    account = create_account(other)
    response = draft(other, account, "DEPOSIT", currency="MXN", amount="1", evidence_ids=[mine])
    assert (response.status_code, set(response.json()["fields"])) == (422, {"evidence_ids"})


def test_one_evidence_supports_several_movements(ws):
    account, shared, extra = create_account(ws), evidence(ws), evidence(ws)
    first = record(ws, account, "DEPOSIT", currency="MXN", amount="1", evidence_ids=[shared, extra])
    second = record(ws, account, "DEPOSIT", currency="MXN", amount="2", evidence_ids=[shared])
    assert set(first["evidence_ids"]) == {shared, extra}
    assert second["evidence_ids"] == [shared]
    listed = {t["id"]: set(t["evidence_ids"]) for t in ws.client.get(f"{API}/transactions").json()["items"]}
    assert listed == {first["id"]: {shared, extra}, second["id"]: {shared}}


def test_a_correction_attaches_evidence_only_to_the_replacement(ws):
    account, proof = create_account(ws), evidence(ws)
    original = record(ws, account, "DEPOSIT", currency="MXN", amount="1")
    replacement = {"account_id": account, "type": "DEPOSIT", "trade_date": "2026-01-05", "currency": "MXN",
                   "amount": "2", "evidence_ids": [proof]}
    created = ws.client.post(f"{API}/transactions/{original['id']}/corrections",
                             json={"reason": "Eran 2", "replacement": replacement})
    assert confirm(ws, created.json()["id"]).json()["evidence_ids"] == [proof]
    items = ws.client.get(f"{API}/transactions").json()["items"]
    assert sorted(len(t["evidence_ids"]) for t in items) == [0, 0, 1]


@pytest.mark.parametrize("ids", [lambda e: [e, e], lambda e: [e] * 11])
def test_repeated_evidence_is_rejected(ws, ids):
    account = create_account(ws)
    assert draft(ws, account, "DEPOSIT", currency="MXN", amount="1", evidence_ids=ids(evidence(ws))).status_code == 422


@pytest.mark.parametrize(
    "sql", ["DELETE FROM transaction_evidence", "UPDATE evidence SET sha256 = 'x'", "DELETE FROM evidence"]
)
def test_the_app_role_cannot_alter_evidence(ws, sql):
    with pytest.raises(DBAPIError, match="permission denied"), workspace_tx(ws.id) as db:
        db.execute(text(sql))


def test_links_are_insert_only_even_for_the_owner(ws, superuser):
    record(ws, create_account(ws), "DEPOSIT", currency="MXN", amount="1", evidence_ids=[evidence(ws)])
    with pytest.raises(DBAPIError, match="solo admite inserción"), superuser.begin() as connection:
        connection.execute(text("DELETE FROM transaction_evidence"))


def test_upload_and_download_are_audited_without_the_name(ws):
    created = upload(ws, unique(), name="estado-privado.png").json()["id"]
    ws.client.get(f"{API}/evidence/{created}")
    response = ws.client.get(f"{API}/audit-events")
    assert {"evidence.create", "evidence.download"} <= {e["action"] for e in response.json()}
    assert "privado" not in response.text
