import pytest

from tests.contract_schema import assert_matches
from tests.ledger_api import API
from tests.trading_api import Phone


def test_responses_match_the_contract(ws, other):
    phone = Phone(ws, activate=False)
    factor, confirm = "/second-factor", "/second-factor/confirm"
    assert_matches(ws.client.get(f"{API}{factor}"), "get", factor, 200)
    assert_matches(phone.start("equivocada"), "post", factor, 401)
    assert_matches(phone.start(), "post", factor, 201)
    assert_matches(phone.confirm(), "post", confirm, 200)
    assert_matches(phone.confirm(phone.code()), "post", confirm, 409)
    assert_matches(phone.start(), "post", factor, 422)
    assert_matches(phone.start(code=phone.code()), "post", factor, 201)
    assert_matches(phone.confirm("000000"), "post", confirm, 422)
    assert_matches(ws.client.get(f"{API}{factor}"), "get", factor, 200)
    # Nada de esto alcanza al otro espacio
    assert other.client.get(f"{API}{factor}").json()["active"] is False


@pytest.mark.parametrize("code", ["12345", "1234567", "12345a", "１２３４５６", 123456, None])
def test_malformed_codes_do_not_count_as_attempts(ws, code, rows):
    phone = Phone(ws)
    assert ws.client.post(f"{API}/second-factor/confirm", json={"code": code}).status_code == 422
    assert ws.client.post(f"{API}/trading-control", json={"kind": "RESUME", "code": code or ""}).status_code == 422
    assert rows("SELECT failures FROM second_factor WHERE workspace_id = :w", w=ws.id) == [{"failures": 0}]
    assert phone.key
