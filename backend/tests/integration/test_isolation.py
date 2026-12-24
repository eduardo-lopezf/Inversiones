import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.database import anonymous_tx, workspace_tx
from tests.contracts_api import bim_account, prlv, record_contract

PRIVATE = "SELECT relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid " \
          "WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace AND a.attname = 'workspace_id'"


def test_every_private_table_forces_rls(rows):
    tables = rows(f"SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname IN ({PRIVATE})")
    assert {"membership", "session", "audit_event"} <= {t["relname"] for t in tables}
    assert all(t["relrowsecurity"] and t["relforcerowsecurity"] for t in tables), tables


def test_without_workspace_there_are_no_rows(ws, rows):
    for table in rows(PRIVATE):
        with anonymous_tx() as db:
            try:
                count = db.execute(text(f'SELECT count(*) FROM "{table["relname"]}"')).scalar()
            except ProgrammingError as error:
                assert "permission denied" in str(error)
            else:
                assert count == 0, table


def test_a_workspace_only_sees_itself(ws, other):
    with workspace_tx(ws.id) as db:
        assert set(db.execute(text("SELECT workspace_id FROM membership")).scalars()) == {ws.id}
        assert set(db.execute(text("SELECT id FROM workspace")).scalars()) == {ws.id}


def test_fixed_income_tables_are_private(ws, other, rows):
    private = {"contract", "contract_terms", "tax_certificate", "withholding_rate"}
    assert private <= {t["relname"] for t in rows(PRIVATE)}
    account = bim_account(ws, deposit=None)
    contract = record_contract(ws, prlv(account))
    assert contract["id"] in [str(i) for i in visible(ws, "contract")]
    assert visible(other, "contract") == visible(other, "contract_terms") == []


def visible(ws, table):
    with workspace_tx(ws.id) as db:
        return list(db.execute(text(f"SELECT id FROM {table}")).scalars())


def test_a_workspace_cannot_write_into_another(ws, other):
    with pytest.raises(DBAPIError, match="row-level security"), workspace_tx(ws.id) as db:
        db.execute(
            text("INSERT INTO session (id, workspace_id, user_id, token_hash, expires_at) "
                 "VALUES (:id, :ws, :user, 'x', now())"),
            {"id": uuid.uuid4(), "ws": other.id, "user": other.user_id},
        )


def test_the_workspace_does_not_leak_to_the_next_transaction(ws):
    with workspace_tx(ws.id):
        pass
    with anonymous_tx() as db:
        assert db.execute(text("SELECT count(*) FROM membership")).scalar() == 0


@pytest.mark.parametrize(
    "sql",
    ["SET ROLE migrator", "SET ROLE identity_resolver", "ALTER TABLE membership DISABLE ROW LEVEL SECURITY",
     'SELECT * FROM "user"', "UPDATE workspace SET name = 'x'", "DELETE FROM session"],
)
def test_the_app_role_cannot_bypass_isolation(ws, sql):
    with pytest.raises(DBAPIError, match="permission denied|must be owner"), workspace_tx(ws.id) as db:
        db.execute(text(sql))


def test_the_app_role_has_no_special_attributes(rows):
    role = rows("SELECT rolsuper, rolbypassrls, rolcreaterole FROM pg_roles WHERE rolname = 'app'")[0]
    assert not any(role.values())


def test_identity_functions_return_only_what_is_needed(ws):
    with anonymous_tx() as db:
        login = db.execute(text("SELECT * FROM find_login(:e)"), {"e": ws.email}).mappings().all()
        assert [set(r) for r in login] == [{"user_id", "password_hash", "workspace_id"}]
        assert not db.execute(text("SELECT * FROM find_login('%')")).all()
        assert not db.execute(text("SELECT * FROM resolve_session('nada')")).all()
