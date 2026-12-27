import pytest

from tests.contract_schema import contract, merge


def test_objects_are_joined_and_lists_concatenated():
    base = {"a": {"x": 1}, "enum": ["A"]}
    assert merge(base, {"a": {"y": 2}, "enum": ["B"], "z": 3}) == {"a": {"x": 1, "y": 2}, "enum": ["A", "B"], "z": 3}
    assert base == {"a": {"x": 1}, "enum": ["A"]}


@pytest.mark.parametrize("extra", [{"a": {"x": 1}}, {"a": {"x": 2}}, {"enum": ["A"]}, {"enum": {"b": 1}}, {"a": 5}])
def test_nothing_can_be_defined_twice(extra):
    with pytest.raises(ValueError, match="/(a|enum)"):
        merge({"a": {"x": 1}, "enum": ["A"]}, extra)


def test_the_effective_contract_has_every_delivery():
    schemas = contract()["components"]["schemas"]
    assert "order_id" in schemas["Transaction"]["properties"]
    assert {"BUY", "PLACEMENT"} <= set(schemas["TransactionType"]["enum"])
    assert {"/portfolio", "/contracts", "/orders"} <= set(contract()["paths"])
