import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.fixed_income.principal import AlreadyStarted, InsufficientPrincipal, NotStarted, track
from app.ledger.legs import reversal_of
from tests.builders import CONTRACT, contract_entry

START = date(2026, 1, 15)


def placed(amount="1000", day=START):
    return contract_entry("PLACEMENT", day, principal=amount)


def returned(amount, day, **more):
    return contract_entry("REDEMPTION", day, principal=amount, **more)


def reverse(entry):
    return reversal_of(entry).stored(uuid.uuid4(), entry.sequence + 10_000)


def test_partial_and_total_return():
    entries = [placed(), returned("400", date(2026, 2, 1)), returned("600", date(2026, 3, 1), interest="5")]
    assert track(entries, date(2026, 1, 31))[CONTRACT].current == 1000
    assert track(entries, date(2026, 2, 1))[CONTRACT].current == 600
    state = track(entries)[CONTRACT]
    assert (state.initial, state.current, state.opened_on) == (1000, 0, None)
    assert state.changes == [(START, D(1000)), (date(2026, 2, 1), D(-400)), (date(2026, 3, 1), D(-600))]


def test_interest_does_not_change_the_principal():
    assert track([placed(), contract_entry("INTEREST", "2026-02-15", interest="9")])[CONTRACT].current == 1000


def test_an_opening_starts_the_contract_at_its_cut_date():
    state = track([contract_entry("OPENING", "2026-02-28", principal="700")])[CONTRACT]
    assert (state.opened_on, state.current) == (date(2026, 2, 28), 700)


def test_returning_too_much_is_rejected_on_the_date_it_happens():
    entries = [placed(), returned("800", date(2026, 3, 1)), returned("300", date(2026, 2, 1))]
    with pytest.raises(InsufficientPrincipal) as error:
        track(entries)
    assert (error.value.available, error.value.requested, error.value.day) == (700, 800, date(2026, 3, 1))


def test_nothing_can_happen_before_the_contract_starts():
    with pytest.raises(NotStarted):
        track([placed(), contract_entry("INTEREST", "2026-01-14", interest="9")])
    with pytest.raises(NotStarted):
        track([contract_entry("INTEREST", "2026-02-15", interest="9")])


def test_a_contract_starts_only_once():
    with pytest.raises(AlreadyStarted):
        track([placed(), contract_entry("OPENING", "2026-02-28", principal="700")])


def test_a_reversed_contract_disappears():
    entry = placed()
    assert track([entry, reverse(entry)]) == {}


@given(st.lists(st.tuples(st.integers(0, 30), st.integers(1, 700)), max_size=8))
def test_the_principal_is_never_negative_on_any_date(returns):
    entries = [placed()]
    for offset, amount in returns:
        candidate = [*entries, returned(str(amount), START + timedelta(days=offset))]
        try:
            track(candidate)
        except InsufficientPrincipal:
            continue
        entries = candidate
    for offset in range(31):
        assert 0 <= track(entries, START + timedelta(days=offset))[CONTRACT].current <= 1000
    # Una reversa devuelve el capital
    if len(entries) > 1:
        assert track([*entries, reverse(entries[-1])]) == track(entries[:-1])
