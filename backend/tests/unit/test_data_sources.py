from pathlib import Path

from app.market_data.sources import SOURCES


def test_every_enabled_source_has_its_terms_on_record():
    document = (Path(__file__).parents[3] / "docs/data-sources.md").read_text()
    assert SOURCES
    for code in SOURCES:
        assert f"## `{code}`" in document
