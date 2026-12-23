"""Fuentes habilitadas. Cada una tiene sus condiciones de uso en docs/data-sources.md; una prueba lo exige."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.market_data import banxico


@dataclass(frozen=True)
class Source:
    # Nulo cuando el dato lo escribe el usuario
    fetch_rates: Callable[[date, date], list[tuple[date, Decimal]]] | None = None


SOURCES = {"manual": Source(), "banxico_fix": Source(banxico.fetch)}
