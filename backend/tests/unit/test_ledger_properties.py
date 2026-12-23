import dataclasses
import random
import uuid
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.ledger.cost import InsufficientPosition, replay
from app.ledger.legs import reversal_of
from app.ledger.positions import cash_balances
from tests.builders import buy, opening, sell, split

START = date(2026, 1, 1)
amounts = st.integers(1, 10_000).map(lambda n: str(Decimal(n) / 100))
operations = st.lists(
    st.tuples(st.sampled_from(["buy", "sell", "split"]), st.integers(0, 20), st.integers(1, 30), amounts), max_size=12
)


def make(operation):
    kind, offset, quantity, price = operation
    day = START + timedelta(days=offset)
    match kind:
        case "buy":
            return buy(day, str(quantity), price, fee="1.10", vat="0.18")
        case "sell":
            return sell(day, str(quantity), price, fee="1.10", vat="0.18")
    return split(day, "1", str(quantity % 3 + 2))


def accepted(ops):
    """Registra cada operación solo si la línea de tiempo completa sigue siendo válida."""
    entries = [opening(START, quantity="50", cost="5000")]
    for operation in ops:
        candidate = [*entries, make(operation)]
        try:
            replay(candidate)
        except InsufficientPosition:
            continue
        entries = candidate
    return entries


@given(operations)
def test_position_and_cost_are_never_negative_on_any_date(ops):
    entries = accepted(ops)
    for offset in range(21):
        for h in replay(entries, as_of=START + timedelta(days=offset)).values():
            assert h.quantity >= 0 and h.cost >= 0
            assert h.quantity > 0 or h.cost == 0


@given(operations, st.data())
def test_a_reversal_restores_the_previous_state(ops, data):
    entries = accepted(ops)
    kinds = st.sampled_from(["buy", "split"])
    extra = make(data.draw(st.tuples(kinds, st.integers(0, 20), st.integers(1, 9), amounts)))
    reversal = reversal_of(extra).stored(uuid.uuid4(), extra.sequence + 1)
    after = [*entries, extra, reversal]
    assert replay(after) == replay(entries)
    before_cash = {k: v for k, v in cash_balances(entries).items() if v.total}
    assert {k: v for k, v in cash_balances(after).items() if v.total} == before_cash
    assert (reversal.trade_date, reversal.settlement_date) == (extra.trade_date, extra.settlement_date)


@given(operations, st.randoms(use_true_random=False))
def test_the_result_does_not_depend_on_reading_order(ops, rng: random.Random):
    entries = accepted(ops)
    shuffled = [dataclasses.replace(e) for e in entries]
    rng.shuffle(shuffled)
    assert replay(shuffled) == replay(entries)
