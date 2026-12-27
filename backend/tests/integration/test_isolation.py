import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.database import anonymous_tx, workspace_tx
from tests.contracts_api import bim_account, prlv, record_contract
from tests.integration.test_ledger_immutable import TRADING
from tests.trading_api import Case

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


def test_trading_tables_are_private(ws, other, rows):
    tables = {t["relname"] for t in rows(PRIVATE)}
    assert {*TRADING, "second_factor", "recovery_code"} <= tables
    case = Case(ws)
    case.approve(case.buy())
    for table in ("trade_order", "order_terms", "order_approval", "second_factor", "trading_limits"):
        assert visible(ws, table) and not visible(other, table), table


def test_an_order_cannot_reference_another_workspace(ws, other):
    theirs, mine = Case(other), Case(ws)
    order = theirs.buy()
    with pytest.raises(DBAPIError, match="foreign key"), workspace_tx(ws.id) as db:
        db.execute(
            text("INSERT INTO order_event (id, workspace_id, order_id, kind, recorded_by)"
                 " VALUES (:id, :ws, :order, 'CAPTURED', :user)"),
            {"id": uuid.uuid4(), "ws": ws.id, "order": order["id"], "user": ws.user_id},
        )
    with pytest.raises(DBAPIError, match="row-level security"), workspace_tx(ws.id) as db:
        db.execute(
            text("INSERT INTO sale_tax_rate (id, workspace_id, listing_id, country, rate, valid_from, source,"
                 " recorded_by) VALUES (:id, :ws, :listing, 'MX', 0, '2026-01-01', 'x', :user)"),
            {"id": uuid.uuid4(), "ws": ws.id, "listing": theirs.a, "user": ws.user_id},
        )
    assert mine.settings()["limits"]


def test_the_password_function_only_answers_in_its_own_workspace(ws, other):
    query = text("SELECT find_password_hash(:u)")
    with workspace_tx(ws.id) as db:
        assert db.scalar(query, {"u": ws.user_id}).startswith("$argon2")
        assert db.scalar(query, {"u": other.user_id}) is None
    with anonymous_tx() as db:
        assert db.scalar(query, {"u": ws.user_id}) is None
