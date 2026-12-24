"""Fechas e importes estimados de 002/quickstart.md, calculados a mano."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.fixed_income.schedule import Payment, Terms, estimate, plan, propose_dates

START = date(2026, 1, 15)
RATES = {2026: D("0.009"), 2027: D("0.0068")}
CEDE_DATES = tuple(date(2026, m, 15) for m in range(2, 13)) + (date(2027, 1, 15),)
CEDE = Terms(D("0.09"), START, CEDE_DATES)
PRLV = Terms(D("0.10"), START, (date(2026, 4, 16),))


def figures(terms, start, end, changes, rates=RATES):
    e = estimate(terms, start, end, changes, rates)
    return e.gross, e.withholding, e.net


def statuses(result):
    return {item.scheduled_date: item.status for item in result.items}


def test_reference_payments():
    assert figures(PRLV, START, date(2026, 4, 16), [(START, D(100000))]) == (D("2527.78"), D("224.38"), D("2303.40"))
    capital = [(START, D(120000))]
    assert figures(CEDE, START, CEDE_DATES[0], capital) == (D("930.00"), D("91.73"), D("838.27"))
    assert figures(CEDE, CEDE_DATES[0], CEDE_DATES[1], capital) == (D("840.00"), D("82.85"), D("757.15"))


def test_a_period_across_two_years_uses_the_rate_of_each_day():
    start, end = date(2026, 11, 16), date(2027, 2, 15)
    terms = Terms(D("0.10"), start, (end,))
    assert (date(2027, 1, 1) - start).days == 46 and (end - date(2027, 1, 1)).days == 45
    assert figures(terms, start, end, [(start, D(100000))])[1] == D("197.26")


def test_without_the_rate_of_a_year_only_the_gross_amount_is_known():
    start, end = date(2026, 11, 16), date(2027, 2, 15)
    result = estimate(Terms(D("0.10"), start, (end,)), start, end, [(start, D(100000))], {2026: D("0.009")})
    assert (result.gross, result.withholding, result.net) == (D("2527.78"), None, None)
    assert result.missing == {2027}


def test_a_partial_return_counts_from_its_day():
    changes = [(START, D(120000)), (date(2026, 1, 25), D(-40000))]
    assert figures(CEDE, START, CEDE_DATES[0], changes)[:2] == (D("720.00"), D("71.01"))


def test_the_basis_is_part_of_the_terms():
    terms = Terms(D("0.10"), START, (date(2026, 4, 16),), interest_basis=365, withholding_basis=360)
    assert figures(terms, START, date(2026, 4, 16), [(START, D(100000))])[:2] == (D("2493.15"), D("227.50"))


def test_a_contract_opened_midway_expects_its_whole_period():
    cut = date(2026, 2, 28)
    result = plan(CEDE, [(cut, D(120000))], cut, [], RATES, as_of=cut)
    march = result.items[1]
    assert (march.estimate.gross, march.estimate.withholding) == (D("840.00"), D("82.85"))
    assert (result.items[0].status, result.items[0].estimate) == ("before_opening", None)
    # Lo devengado también cuenta desde el 15 de febrero: 13 días
    assert result.accrued == D("390.00")


def test_accrued_interest():
    changes = [(START, D(120000))]
    assert plan(CEDE, changes, None, [], RATES, date(2026, 4, 30)).accrued == D("450.00")
    assert plan(CEDE, changes, None, [], RATES, date(2026, 4, 15)).accrued == 0
    assert plan(PRLV, [(START, D(100000))], None, [], RATES, date(2026, 4, 16)).accrued == 0
    assert plan(PRLV, [(START, D(100000))], None, [], RATES, date(2026, 5, 1)).accrued == 0


def test_everything_returned_early_cancels_what_follows():
    changes = [(START, D(120000)), (date(2026, 2, 25), D(-120000))]
    result = plan(CEDE, changes, None, [], RATES, date(2026, 6, 1))
    assert statuses(result)[date(2026, 2, 15)] == "overdue"
    assert {s for d, s in statuses(result).items() if d >= date(2026, 3, 15)} == {"cancelled"}
    assert all(i.estimate is None and i.principal == 0 for i in result.items[1:])
    assert result.accrued == 0


def test_maturity_is_not_paid_while_there_is_principal():
    paid = {"trade_date": date(2026, 4, 16), "scheduled_date": date(2026, 4, 16)}
    only_interest = Payment(**paid, gross=D("2527.78"), withholding=D("224.38"))
    item = plan(PRLV, [(START, D(100000))], None, [only_interest], RATES, date(2026, 4, 17)).items[0]
    assert (item.status, item.principal, item.paid.gross) == ("overdue", D(100000), D("2527.78"))

    both = [only_interest, Payment(**paid, principal=D(100000))]
    changes = [(START, D(100000)), (date(2026, 4, 16), D(-100000))]
    item = plan(PRLV, changes, None, both, RATES, date(2026, 4, 17)).items[0]
    assert (item.status, item.principal) == ("paid", 0)
    assert (item.paid.principal, item.paid.net, item.paid.gross_difference) == (D(100000), D("2303.40"), 0)


def test_status_of_each_date():
    changes = [(START, D(120000))]
    february = Payment(date(2026, 2, 16), CEDE_DATES[0], gross=D("930.50"), withholding=D("91.73"))
    result = plan(CEDE, changes, None, [february], RATES, date(2026, 4, 15))
    assert [i.status for i in result.items[:4]] == ["paid", "overdue", "expected", "expected"]
    assert (result.items[0].paid.gross_difference, result.items[0].paid.withholding_difference) == (D("0.50"), 0)
    assert result.items[0].paid.paid_on == date(2026, 2, 16)
    assert (result.items[-1].is_maturity, result.items[-1].principal) == (True, D(120000))


def test_missing_rates_are_named():
    assert plan(CEDE, [(START, D(120000))], None, [], {2026: D("0.009")}, START).missing == [2027]


@pytest.mark.parametrize(("start", "maturity", "expected"), [
    (date(2026, 1, 15), date(2026, 4, 15), ["02-15", "03-15", "04-15"]),
    (date(2026, 1, 31), date(2026, 5, 31), ["02-28", "03-31", "04-30", "05-31"]),
    (date(2026, 1, 15), date(2026, 3, 20), ["02-15", "03-15", "03-20"]),
    (date(2026, 1, 15), date(2026, 1, 30), ["01-30"]),
])
def test_proposed_dates_of_a_cede(start, maturity, expected):
    assert [f"{d:%m-%d}" for d in propose_dates("CEDE", start, maturity)] == expected


def test_a_prlv_pays_once():
    assert propose_dates("PRLV", START, START + timedelta(days=364)) == [START + timedelta(days=364)]
