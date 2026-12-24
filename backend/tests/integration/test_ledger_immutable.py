import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import workspace_tx
from tests.contracts_api import bim_account, prlv, record_contract
from tests.ledger_api import create_account, create_listing, record

CHANGES = [
    "UPDATE transaction SET note = 'x'", "DELETE FROM transaction",
    "UPDATE transaction_leg SET amount = 1", "DELETE FROM transaction_leg",
    "UPDATE contract SET product = 'CEDE'", "DELETE FROM contract",
    "UPDATE contract_terms SET annual_rate = 1", "DELETE FROM contract_terms",
    "UPDATE tax_certificate SET withholding = 0", "DELETE FROM tax_certificate",
    "UPDATE withholding_rate SET rate = 0", "DELETE FROM withholding_rate",
]


@pytest.mark.parametrize("sql", CHANGES)
def test_the_app_role_cannot_change_movements(ws, sql):
    with pytest.raises(DBAPIError, match="permission denied"), workspace_tx(ws.id) as db:
        db.execute(text(sql))


@pytest.mark.parametrize("sql", [*CHANGES, "TRUNCATE transaction CASCADE"])
def test_not_even_the_owner_can_change_movements(ws, superuser, sql):
    record(ws, create_account(ws), "DEPOSIT", currency="MXN", amount="10")
    with pytest.raises(DBAPIError, match="solo admite inserción"), superuser.begin() as connection:
        connection.execute(text(sql))


def test_the_database_rejects_references_to_another_workspace(ws, other):
    mine, theirs, listing = create_account(ws), create_account(other), create_listing(other)
    insert = text(
        "INSERT INTO transaction (id, workspace_id, account_id, type, trade_date, settlement_date, source, recorded_by)"
        " VALUES (:id, :ws, :account, 'DEPOSIT', '2026-01-05', '2026-01-05', 'manual', :user)"
    )
    with pytest.raises(DBAPIError, match="foreign key"), workspace_tx(ws.id) as db:
        db.execute(insert, {"id": uuid.uuid4(), "ws": ws.id, "account": theirs, "user": ws.user_id})
    with pytest.raises(DBAPIError, match="row-level security"), workspace_tx(ws.id) as db:
        movement = uuid.uuid4()
        db.execute(insert, {"id": movement, "ws": ws.id, "account": mine, "user": ws.user_id})
        db.execute(
            text("INSERT INTO transaction_leg (id, workspace_id, transaction_id, position, kind, category, listing_id,"
                 " quantity) VALUES (:id, :ws, :t, 0, 'SECURITY', 'principal', :listing, 1)"),
            {"id": uuid.uuid4(), "ws": ws.id, "t": movement, "listing": listing},
        )


def test_a_movement_cannot_use_a_contract_of_another_account_or_workspace(ws, other):
    mine, second, theirs = bim_account(ws), bim_account(ws, "Otra"), bim_account(other)
    own = record_contract(ws, prlv(mine))["id"]
    foreign = record_contract(other, prlv(theirs))["id"]
    insert = text(
        "INSERT INTO transaction (id, workspace_id, account_id, contract_id, type, trade_date, settlement_date, source,"
        " recorded_by) VALUES (:id, :ws, :account, :contract, :type, '2026-02-15', '2026-02-15', 'manual', :user)"
    )

    def attempt(contract, account=mine, type_="INTEREST"):
        with workspace_tx(ws.id) as db:
            db.execute(insert, {"id": uuid.uuid4(), "ws": ws.id, "account": account, "contract": contract,
                                "type": type_, "user": ws.user_id})

    attempt(own)
    for contract, account in ((own, second), (foreign, mine)):
        with pytest.raises(DBAPIError, match="foreign key"):
            attempt(contract, account)
    for contract, type_ in ((None, "PLACEMENT"), (own, "DEPOSIT")):
        with pytest.raises(DBAPIError, match="check constraint"):
            attempt(contract, type_=type_)
