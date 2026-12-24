import re
from decimal import Decimal
from pathlib import Path

from app.market_data.sources import SOURCES


def test_every_enabled_source_has_its_terms_on_record():
    document = (Path(__file__).parents[3] / "docs/data-sources.md").read_text()
    assert SOURCES
    for code in SOURCES:
        assert f"## `{code}`" in document


def test_every_included_withholding_rate_is_on_record():
    """Lo que carga una migración debe coincidir con el documento: año, tasa y fuente."""
    root = Path(__file__).parents[3]
    document = (root / "docs/data-sources.md").read_text()
    migrations = "".join(p.read_text() for p in sorted((root / "backend/migrations/versions").glob("*.py")))
    included = re.findall(r"'MX', (\d{4}), ([\d.]+), '([^']+)'", migrations)
    assert len(included) >= 2
    for year, rate, source in included:
        assert f"| {year} | {Decimal(rate) * 100:.2f} % | {source} |" in document
