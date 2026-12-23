from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import workspace_tx
from tests.ledger_api import API, confirm, create_account, create_listing, draft, record


@pytest.fixture
def account(ws):
    return create_account(ws)


@pytest.fixture
def listing(ws, account):
    listing = create_listing(ws)
    record(ws, account, "OPENING", "2026-01-02", listing_id=listing, quantity="10", currency="MXN", amount="100")
    return listing


def reconcile(ws, account, listing, day="2026-01-10", quantity="10", total="100"):
    body = {"account_id": account, "as_of": day, "securities": [{"listing_id": listing, "quantity": quantity}],
            "cash": [{"currency": "MXN", "total": total}]}
    response = ws.client.post(f"{API}/reconciliations", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def recalculate(ws, item):
    response = ws.client.post(f"{API}/reconciliations/{item['id']}/recalculate")
    assert response.status_code == 200, response.text
    return response.json()


def status(ws, item):
    return next(r["status"] for r in ws.client.get(f"{API}/reconciliations").json() if r["id"] == item["id"])


def test_registering_what_was_missing_balances_it(ws, account, listing):
    item = reconcile(ws, account, listing, total="118")
    assert item["status"] == "differences"
    record(ws, account, "DIVIDEND", "2026-01-07", listing_id=listing, currency="MXN", amount="20", withholding="2")
    # Sigue con diferencias hasta que se recalcula
    assert status(ws, item) == "differences"
    updated = recalculate(ws, item)
    assert (updated["id"], updated["status"]) == (item["id"], "balanced")
    cash = next(i for i in updated["items"] if i["kind"] == "CASH_TOTAL")
    assert (cash["observed"], cash["calculated"], cash["difference"]) == ("118", "118", "0")


@pytest.mark.parametrize(
    ("day", "expected"), [("2026-01-09", "needs_review"), ("2026-01-10", "needs_review"), ("2026-01-11", "balanced")]
)
def test_an_earlier_movement_requires_review(ws, account, listing, day, expected):
    item = reconcile(ws, account, listing)
    record(ws, account, "DEPOSIT", day, currency="MXN", amount="5")
    assert status(ws, item) == expected


def test_a_movement_in_another_account_does_not_matter(ws, account, listing):
    item = reconcile(ws, account, listing)
    record(ws, create_account(ws, "Otra"), "DEPOSIT", currency="MXN", amount="5")
    assert status(ws, item) == "balanced"


def test_a_draft_alone_does_not_require_review(ws, account, listing):
    item = reconcile(ws, account, listing)
    draft(ws, account, "DEPOSIT", currency="MXN", amount="5")
    assert status(ws, item) == "balanced"


@pytest.mark.parametrize("new_date", ["2026-01-05", "2026-01-20"])
def test_a_correction_requires_review_from_the_original_date(ws, account, listing, new_date):
    deposit = record(ws, account, "DEPOSIT", "2026-01-05", currency="MXN", amount="5")
    item = reconcile(ws, account, listing, total="105")
    replacement = {"account_id": account, "type": "DEPOSIT", "trade_date": new_date, "currency": "MXN", "amount": "6"}
    created = ws.client.post(f"{API}/transactions/{deposit['id']}/corrections",
                             json={"reason": "Fecha o importe", "replacement": replacement})
    assert confirm(ws, created.json()["id"]).status_code == 200
    assert status(ws, item) == "needs_review"
    assert recalculate(ws, item)["status"] == "differences"


def test_recalculating_follows_positions_that_appear_and_disappear(ws, account, listing):
    item = reconcile(ws, account, listing)
    second = create_listing(ws)
    added = record(ws, account, "OPENING", "2026-01-05", listing_id=second, quantity="3")
    updated = recalculate(ws, item)
    assert (None, "3", "-3") in [(i["observed"], i["calculated"], i["difference"]) for i in updated["items"]]
    created = ws.client.post(f"{API}/transactions/{added['id']}/corrections", json={"reason": "No existió"})
    confirm(ws, created.json()["id"])
    final = recalculate(ws, item)
    assert final["status"] == "balanced"
    assert all(i["observed"] is not None for i in final["items"])


def test_the_account_shows_its_most_recent_reconciliation(ws, account, listing):
    def seen():
        portfolio = ws.client.get(f"{API}/portfolio").json()["reconciliation"][0]
        listed = ws.client.get(f"{API}/accounts").json()[0]["reconciliation_status"]
        assert listed == portfolio["status"]
        return portfolio["status"], portfolio["as_of"]

    assert seen() == ("never", None)
    reconcile(ws, account, listing, "2026-01-10")
    assert seen() == ("balanced", "2026-01-10")
    reconcile(ws, account, listing, "2026-01-05", quantity="9")
    assert seen() == ("balanced", "2026-01-10")
    reconcile(ws, account, listing, "2026-01-10", quantity="9")
    assert seen() == ("differences", "2026-01-10")


def test_a_balanced_result_never_hides_a_simultaneous_movement(ws, account, listing):
    ids = [draft(ws, account, "DEPOSIT", currency="MXN", amount=str(n)).json()["id"] for n in range(1, 5)]
    with ThreadPoolExecutor(8) as pool:
        confirmed = [pool.submit(confirm, ws, i) for i in ids]
        made = [pool.submit(reconcile, ws, account, listing) for _ in ids]
        assert all(f.result().status_code == 200 for f in confirmed)
        items = [f.result() for f in made]
    assert "balanced" not in {status(ws, item) for item in items}


def test_observed_values_cannot_be_changed_nor_deleted(ws, account, listing):
    reconcile(ws, account, listing)
    with pytest.raises(DBAPIError, match="permission denied"), workspace_tx(ws.id) as db:
        db.execute(text("UPDATE reconciliation_item SET observed = 1"))
    with workspace_tx(ws.id) as db:
        assert db.execute(text("DELETE FROM reconciliation_item")).rowcount == 0
