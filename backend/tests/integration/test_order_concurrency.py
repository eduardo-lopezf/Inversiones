"""Dos solicitudes a la vez no pueden gastar lo mismo (SC-006, SC-007)."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.ledger_api import confirm, draft
from tests.trading_api import Case, code_of, day, ok


def together(*calls):
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result() for f in [pool.submit(c) for c in calls]]


@pytest.mark.parametrize("kind", ["cash", "shares", "month"])
def test_two_orders_that_together_exceed(ws, kind):
    case = Case(ws)
    if kind != "month":
        ok(case.limits("60000", "120000"))
    pair = {
        "cash": lambda: case.buy("11"), "shares": lambda: case.sell("101"), "month": lambda: case.sell("32"),
    }[kind]
    orders, codes = [pair(), pair()], [case.phone.code(), case.phone.code()]
    # El primer código solo vale si se usa antes que el segundo; ambos están dentro de la tolerancia
    results = together(*(lambda o=o, c=c: case.try_approve(o, c) for o, c in zip(orders, codes, strict=True)))
    statuses = [case.get(o)["status"] for o in orders]
    assert statuses.count("approved") <= 1
    if "approved" not in statuses:
        pytest.fail(str([r.text for r in results]))
    rejected = orders[statuses.index("prepared")]
    expected = {"cash": "insufficient_cash", "shares": "insufficient_position", "month": "month_limit"}[kind]
    assert code_of(case.try_approve(rejected)) == expected


def test_ten_equal_requests_prepare_one_order(ws, rows):
    case, request = Case(ws), uuid.uuid4().hex
    results = together(*[lambda: case.prepare(request_id=request)] * 10)
    assert {r.status_code for r in results} == {201}
    assert len({r.json()["id"] for r in results}) == 1
    assert len(rows("SELECT id FROM trade_order WHERE workspace_id = :w", w=ws.id)) == 1
    different = case.prepare(quantity="18", request_id=request)
    assert (different.status_code, code_of(different)) == (409, "request_reused")


def test_the_same_identifier_is_independent_in_each_workspace(ws, other):
    request = uuid.uuid4().hex
    ids = {ok(Case(w).prepare(request_id=request), 201)["id"] for w in (ws, other)}
    assert len(ids) == 2


def test_double_approval(ws, rows):
    case = Case(ws)
    order, code = case.buy(), case.phone.code()
    results = together(*[lambda: case.try_approve(order, code)] * 4)
    assert {r.status_code for r in results} == {200}
    assert len(rows("SELECT id FROM order_approval WHERE workspace_id = :w", w=ws.id)) == 1


def test_a_withdrawal_and_an_approval_at_the_same_time(ws):
    """El retiro es un hecho y siempre entra; la aprobación ve el efectivo de antes o de después, nunca a medias."""
    case = Case(ws)
    order, code = case.buy(), case.phone.code()
    withdrawal = ok(draft(ws, case.account, "WITHDRAWAL", day(), currency="MXN", amount="9000"), 201)
    approved, confirmed = together(
        lambda: case.try_approve(order, code), lambda: confirm(ws, withdrawal["id"])
    )
    assert confirmed.status_code == 200
    if approved.status_code != 200:
        assert code_of(approved) == "insufficient_cash"
    # Si se aprobó antes del retiro, capturarla ya no pasa la validación
    assert not case.get(order)["can_capture"]
