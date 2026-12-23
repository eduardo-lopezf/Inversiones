import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import anonymous_tx, workspace_tx
from tests.conftest import PASSWORD


@pytest.mark.parametrize("sql", ["UPDATE audit_event SET action = 'x'", "DELETE FROM audit_event"])
def test_audit_is_append_only_for_the_app(ws, sql):
    with pytest.raises(DBAPIError, match="permission denied"), workspace_tx(ws.id) as db:
        db.execute(text(sql))


@pytest.mark.parametrize("sql", ["UPDATE audit_event SET action = 'x'", "DELETE FROM audit_event",
                                 "TRUNCATE audit_event"])
def test_audit_is_append_only_even_for_the_owner(ws, superuser, sql):
    with pytest.raises(DBAPIError, match="solo admite inserción"), superuser.begin() as connection:
        connection.execute(text(sql))


def test_login_is_audited_and_visible_only_to_its_workspace(ws, other):
    mine = ws.client.get("/api/v1/audit-events").json()
    assert [e["action"] for e in mine] == ["session.login"]
    assert mine[0]["actor_id"] == str(ws.user_id)
    theirs = other.client.get("/api/v1/audit-events").json()
    assert not {e["id"] for e in mine} & {e["id"] for e in theirs}


def test_failed_login_is_recorded_without_workspace_email_or_password(ws, anonymous, rows):
    email = f"{uuid.uuid4().hex}@example.test"
    before = {r["id"] for r in rows("SELECT id FROM audit_event WHERE workspace_id IS NULL")}
    assert anonymous.post("/api/v1/session", json={"email": email, "password": PASSWORD}).status_code == 401
    new = [r for r in rows("SELECT * FROM audit_event WHERE workspace_id IS NULL") if r["id"] not in before]
    assert len(new) == 1
    assert (new[0]["action"], new[0]["outcome"]) == ("session.login", "denied")
    assert email not in str(new) and PASSWORD not in str(new)
    assert "denied" not in {e["outcome"] for e in ws.client.get("/api/v1/audit-events").json()}


def test_events_without_workspace_cannot_impersonate_a_user(ws):
    with pytest.raises(DBAPIError, match="row-level security"), anonymous_tx() as db:
        db.execute(
            text("INSERT INTO audit_event (id, actor_type, actor_id, action, outcome) "
                 "VALUES (:id, 'user', :user, 'x', 'ok')"),
            {"id": uuid.uuid4(), "user": ws.user_id},
        )
