"""Agregar renta fija no cambia ninguna cifra de Banamex (002, SC-007)."""

import json
from pathlib import Path

from tests.banamex_case import build, collect

BEFORE = json.loads((Path(__file__).parents[1] / "fixtures/banamex_before.json").read_text())


def missing_or_different(before, now, path=""):
    """Lo que ya existía debe seguir igual. Los campos nuevos no cuentan."""
    if isinstance(before, dict):
        for key, value in before.items():
            yield from missing_or_different(value, now[key], f"{path}.{key}") if key in now else [f"{path}.{key}"]
    elif isinstance(before, list):
        if len(before) != len(now):
            yield path
        else:
            for n, (a, b) in enumerate(zip(before, now, strict=True)):
                yield from missing_or_different(a, b, f"{path}[{n}]")
    elif before != now:
        yield f"{path}: {before!r} -> {now!r}"


def test_the_figures_of_banamex_are_the_same_as_before(ws):
    build(ws)
    assert BEFORE["portfolio"]["positions"]
    assert list(missing_or_different(BEFORE, collect(ws))) == []


def test_the_comparison_notices_changes():
    assert list(missing_or_different({"a": [{"b": "1"}], "c": "x"}, {"a": [{"b": "2", "n": "3"}]})) == [
        ".a[0].b: '1' -> '2'", ".c"]
