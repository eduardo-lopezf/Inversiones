import dataclasses
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.trading.status import IN_PROGRESS, Approval, Facts, Pause, needs_confirmation, status_of, valid_approval

TODAY = date(2026, 3, 10)
NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
TERMS, OLD = uuid.UUID(int=1), uuid.UUID(int=2)
APPROVED = (Approval(TERMS, NOON),)
HOUR = timedelta(hours=1)
BASE = Facts(TERMS, D(19), TODAY)


def facts(**changes):
    return dataclasses.replace(BASE, **changes)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [({}, "prepared"), ({"approvals": APPROVED}, "approved"),
     ({"approvals": (Approval(OLD, NOON),)}, "prepared"),
     ({"approvals": APPROVED, "valid_until": TODAY - timedelta(1)}, "expired"),
     ({"approvals": APPROVED, "captured": True}, "captured"),
     ({"captured": True, "valid_until": TODAY - timedelta(1)}, "captured"),
     ({"captured": True, "filled": D(10)}, "partial"), ({"filled": D(10)}, "partial"),
     ({"filled": D(10), "closed": "cancelled"}, "cancelled"), ({"captured": True, "closed": "rejected"}, "rejected"),
     ({"closed": "expired"}, "expired"), ({"filled": D(19), "closed": "cancelled"}, "filled"),
     ({"filled": D(20)}, "filled")],
)
def test_first_matching_condition_wins(changes, expected):
    assert status_of(facts(**changes), TODAY, Pause()) == expected


@pytest.mark.parametrize(
    ("pause", "valid"),
    [(Pause(True, NOON - HOUR), False), (Pause(True, NOON + HOUR), False), (Pause(False, NOON + HOUR), False),
     (Pause(False, NOON - HOUR), True), (Pause(), True)],
)
def test_a_pause_invalidates_what_was_approved_before_it(pause, valid):
    approved = facts(approvals=APPROVED)
    assert bool(valid_approval(approved, TODAY, pause)) is valid
    assert status_of(approved, TODAY, pause) == ("approved" if valid else "prepared")


def test_approving_again_after_a_pause_is_valid():
    again = facts(approvals=(*APPROVED, Approval(TERMS, NOON + 2 * HOUR)))
    assert valid_approval(again, TODAY, Pause(False, NOON + HOUR)).approved_at == NOON + 2 * HOUR


@pytest.mark.parametrize("status", ["captured", "partial"])
def test_what_is_already_at_the_institution_asks_for_confirmation(status):
    late = facts(valid_until=TODAY - timedelta(1))
    assert needs_confirmation(status, late, TODAY, Pause(), False)
    assert needs_confirmation(status, facts(), TODAY, Pause(True, NOON), False)
    assert needs_confirmation(status, facts(), TODAY, Pause(), True)
    assert not needs_confirmation(status, facts(), TODAY, Pause(False, NOON), False)
    assert not needs_confirmation("approved", late, TODAY, Pause(True, NOON), True)


moments = st.integers(-5, 5).map(lambda h: NOON + h * HOUR)
approvals = st.lists(st.builds(Approval, st.sampled_from([TERMS, OLD]), moments), max_size=4).map(tuple)


@given(
    approvals, moments | st.none(), st.booleans(), st.integers(-3, 3), st.integers(0, 25), st.booleans(),
    st.sampled_from([None, "cancelled", "rejected", "expired"]),
)
def test_only_a_current_approval_makes_an_order_approved(given_, last_pause, active, days, filled, captured, closed):
    f = facts(approvals=given_, valid_until=TODAY + timedelta(days), filled=D(filled), captured=captured, closed=closed)
    pause = Pause(active and last_pause is not None, last_pause)
    status = status_of(f, TODAY, pause)
    if status == "approved":
        assert days >= 0 and not pause.active and not captured and not filled and not closed
        assert any(a.terms_id == TERMS and (last_pause is None or a.approved_at > last_pause) for a in given_)
    if status in IN_PROGRESS:
        assert closed is None and filled < 19
