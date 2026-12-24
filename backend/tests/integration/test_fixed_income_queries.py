"""Calendario, intereses y constancias a fechas fijas, con el caso de 002/quickstart.md."""

from datetime import date

import pytest

from app.fixed_income import calendar
from app.identity.context import Context
from tests.contracts_api import (
    CEDE_PAID,
    bim_account,
    cede,
    certificate,
    get,
    interest,
    payments_of,
    prlv,
    record_contract,
)
from tests.files import evidence
from tests.ledger_api import API, confirm, record


@pytest.fixture
def account(ws):
    return bim_account(ws)


def at(ws, today, start, end):
    """El calendario como se vería en otra fecha."""
    with Context(ws.user_id, ws.id).tx() as db:
        found = calendar.payment_calendar(db, date.fromisoformat(start), date.fromisoformat(end),
                                          date.fromisoformat(today))
    return found.model_dump(mode="json", by_alias=True)


def dates(items):
    return [(i["alias"], i["scheduled_date"], i["status"]) for i in items]


def cancel(ws, movement):
    response = ws.client.post(f"{API}/transactions/{movement}/corrections",
                              json={"reason": "Error de captura", "replacement": None})
    assert response.status_code == 201, response.text
    assert confirm(ws, response.json()["id"]).status_code == 200


def test_future_payments_with_their_estimates(ws, account):
    record_contract(ws, cede(account))
    record_contract(ws, prlv(account))
    found = at(ws, "2026-04-20", "2026-04-20", "2026-07-19")
    assert found["overdue"] == []
    assert dates(found["items"]) == [
        ("CEDE enero", f"2026-0{month}-15", "expected") for month in (5, 6, 7)]
    # 30, 31 y 30 días de 120,000 al 9 %
    assert found["totals"] == {"principal": "0", "gross": "2730", "withholding": "269.27", "net": "2460.73"}
    assert at(ws, "2026-04-20", "2027-01-01", "2027-01-31")["totals"]["principal"] == "120000"


def test_what_is_overdue_is_never_hidden_or_repeated(ws, account):
    record_contract(ws, cede(account, CEDE_PAID[:1]))
    outside = at(ws, "2026-04-15", "2026-04-15", "2026-04-30")
    assert dates(outside["overdue"]) == [("CEDE enero", "2026-03-15", "overdue")]
    # El mismo día de pago todavía no está vencido
    assert dates(outside["items"]) == [("CEDE enero", "2026-04-15", "expected")]
    assert outside["totals"]["gross"] == "1770"
    inside = at(ws, "2026-04-15", "2026-02-01", "2026-03-31")
    assert dates(inside["items"]) == [("CEDE enero", "2026-02-15", "paid")]
    # Lo pagado no se espera otra vez
    assert (dates(inside["overdue"]), inside["totals"]["gross"]) == (dates(outside["overdue"]), "840")


def test_cancelled_dates_are_not_expected(ws, account):
    contract = record_contract(ws, cede(account, ()))
    record(ws, account, "REDEMPTION", "2026-02-10", contract_id=contract["id"], principal="120000", interest="780")
    found = at(ws, "2026-04-20", "2026-01-01", "2027-12-31")
    assert (found["overdue"], found["items"], found["totals"]["net"]) == ([], [], "0")


def test_a_maturity_with_only_its_interest_still_expects_the_principal(ws, account):
    record_contract(ws, prlv(account, [interest("2026-04-16", "2527.78", "224.38")]))
    found = at(ws, "2026-04-20", "2026-04-20", "2026-04-30")
    assert dates(found["overdue"]) == [("PRLV enero", "2026-04-16", "overdue")]
    assert found["totals"] == {"principal": "100000", "gross": "0", "withholding": "0", "net": "0"}


def test_a_missing_rate_is_named_and_not_guessed(ws, account):
    terms = {"start_date": "2025-11-03", "payment_dates": ["2026-02-02"]}
    record_contract(ws, prlv(account, (), terms=terms))
    found = at(ws, "2026-01-10", "2026-01-10", "2026-02-28")
    assert (found["missing"], found["totals"]) == (
        ["2025"], {"principal": "100000", "gross": "2527.78", "withholding": None, "net": None})
    # Un periodo sin ese pago no necesita la tasa
    assert at(ws, "2026-01-10", "2026-01-10", "2026-01-31")["missing"] == []


def test_interest_counts_on_the_day_it_was_paid(ws, account):
    terms = {"start_date": "2025-10-02", "payment_dates": ["2025-11-02", "2025-12-31", "2026-02-02"]}
    paid = [interest("2025-11-02", "930", "80"), interest("2026-01-02", "1770", "150", scheduled="2025-12-31")]
    contract = record_contract(ws, cede(account, paid, terms=terms))
    second = bim_account(ws, "Otra cuenta")
    record_contract(ws, prlv(second))
    body = get(ws, "/interest", start="2025-01-01", end="2026-12-31")
    assert [(i["alias"], i["year"], i["gross"]) for i in body["items"]] == [
        ("CEDE enero", 2026, "1770"), ("PRLV enero", 2026, "2527.78"), ("CEDE enero", 2025, "930")]
    assert [(y["year"], y["gross"], y["withholding"], y["net"]) for y in body["years"]] == [
        (2026, "4297.78", "374.38", "3923.4"), (2025, "930", "80", "850")]
    assert body["total"]["net"] == "4773.4"
    assert get(ws, "/interest", start="2026-01-03", end="2026-04-15")["items"] == []

    # Un pago cancelado deja de contar
    cancel(ws, next(t["id"] for t in payments_of(ws, contract["id"]) if t["trade_date"] == "2026-01-02"))
    assert get(ws, "/interest", start="2025-01-01", end="2026-12-31")["years"][0]["gross"] == "2527.78"


def test_a_return_of_principal_alone_is_not_interest(ws, account):
    contract = record_contract(ws, cede(account, ()))
    record(ws, account, "REDEMPTION", "2026-01-25", contract_id=contract["id"], principal="40000")
    period = {"start": "2026-01-01", "end": "2026-12-31"}
    assert get(ws, "/interest", **period)["items"] == []
    export = ws.client.get(f"{API}/interest/export", params={"from": "2026-01-01", "to": "2026-12-31"})
    assert len(export.text.splitlines()) == 1


def test_the_latest_certificate_counts_and_follows_the_ledger(ws, account):
    file = evidence(ws)
    record_contract(ws, prlv(account))
    assert certificate(ws, account, interest="1").status_code == 201
    second = certificate(ws, account, interest="2527.78", withholding="224.38", evidence_id=file).json()
    assert get(ws, "/tax-certificates") == [second]
    assert (second["interest_difference"], second["withholding_difference"], second["evidence_id"]) == ("0", "0", file)
    # Un pago posterior cambia la comparación, no la constancia
    record_contract(ws, cede(account, CEDE_PAID[:1]))
    [now] = get(ws, "/tax-certificates")
    assert (now["nominal_interest"], now["interest_difference"], now["withholding_difference"]) == (
        "2527.78", "-930", "-91.73")
    events = ws.client.get(f"{API}/audit-events").json()
    assert [e["action"] for e in events].count("tax_certificate.create") == 2


def test_each_account_and_year_has_its_own_certificate(ws, account):
    second = bim_account(ws, "Otra cuenta")
    record_contract(ws, prlv(second))
    certificate(ws, account, 2025, "0", "0")
    certificate(ws, account, 2026, "0", "0")
    certificate(ws, second, 2026, "2527.78", "224.38")
    found = get(ws, "/tax-certificates")
    assert [(c["account_id"], c["year"], c["recorded_interest"]) for c in found] == [
        (account, 2026, "0"), (second, 2026, "2527.78"), (account, 2025, "0")]


def test_an_incomplete_history_is_pointed_out(ws, account):
    record_contract(ws, cede(account, CEDE_PAID[1:], opening_date="2026-02-28",
                             terms={"start_date": "2025-12-15"}))
    years = {year: certificate(ws, account, year).json()["history_complete"] for year in (2024, 2025, 2026)}
    assert years == {2024: True, 2025: False, 2026: False}
