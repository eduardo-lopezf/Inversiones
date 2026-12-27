from datetime import date

import pytest

from app.trading.rules import last_scheduled


@pytest.mark.parametrize(
    ("days", "today", "expected"),
    [([], date(2026, 5, 10), None), ([15], date(2026, 5, 15), date(2026, 5, 15)),
     ([15], date(2026, 5, 14), date(2026, 4, 15)), ([1, 15], date(2026, 5, 14), date(2026, 5, 1)),
     ([28], date(2026, 3, 1), date(2026, 2, 28)), ([5, 28], date(2026, 1, 4), date(2025, 12, 28))],
)
def test_the_most_recent_scheduled_date(days, today, expected):
    assert last_scheduled(days, today) == expected
