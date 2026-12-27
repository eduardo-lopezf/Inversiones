"""Agregar órdenes no cambia ninguna cifra de BIM. Las de Banamex, en test_banamex_unchanged.py."""

import json
from pathlib import Path

from tests.bim_case import build, collect
from tests.integration.test_banamex_unchanged import missing_or_different

BEFORE = json.loads((Path(__file__).parents[1] / "fixtures/bim_before.json").read_text())


def test_the_figures_of_bim_are_the_same_as_before(ws):
    build(ws)
    assert BEFORE["portfolio"]["contracts"]
    assert list(missing_or_different(BEFORE, collect(ws))) == []
