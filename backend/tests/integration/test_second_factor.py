import logging
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.identity import service, totp
from tests.conftest import new_client
from tests.ledger_api import API, audited
from tests.trading_api import Case, Phone, clock, code_of, ok, post, shift


def state(ws):
    return ok(ws.client.get(f"{API}/second-factor"))


def resume(ws, code):
    """Una operación que gasta un código."""
    ok(post(ws, "/trading-control", kind="PAUSE"))
    return post(ws, "/trading-control", kind="RESUME", code=code)


def actions(ws):
    return [(e["action"], e["outcome"]) for e in ws.client.get(f"{API}/audit-events").json()]


def test_activation(ws):
    assert state(ws) == {"active": False, "activated_at": None, "locked_until": None, "recovery_codes_left": 0}
    phone = Phone(ws, activate=False)
    started = ok(phone.start(), 201)
    size = len(started["qr"])
    assert size >= 21 and {len(row) for row in started["qr"]} == {size}
    assert not state(ws)["active"]
    ok(phone.confirm())
    assert len(set(phone.recovery_codes)) == 10
    assert state(ws)["active"] and state(ws)["recovery_codes_left"] == 10
    assert ("second_factor.activate", "ok") in actions(ws)


def test_an_unfinished_activation_expires(ws, superuser):
    phone = Phone(ws, activate=False)
    assert code_of(post(ws, "/second-factor/confirm", code="123456")) == "activation_expired"
    phone.start()
    shift(superuser, "UPDATE second_factor SET created_at = created_at - interval '10 minutes' WHERE workspace_id = :w",
          w=ws.id)
    expired = phone.confirm()
    assert (expired.status_code, code_of(expired)) == (409, "activation_expired")


def test_a_code_is_used_once(ws):
    phone = Phone(ws)
    code = phone.code()
    assert resume(ws, code).status_code == 200
    again = resume(ws, code)
    assert (again.status_code, code_of(again)) == (422, "invalid_code")


def test_two_simultaneous_uses_of_a_code(ws):
    case = Case(ws)
    orders, code = [case.buy("1"), case.buy("2")], case.phone.code()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda o: case.try_approve(o, code).status_code, orders))
    assert sorted(results) == [200, 422]


def test_a_failure_counts_although_the_operation_is_reverted(ws, rows):
    phone = Phone(ws)
    assert resume(ws, phone.wrong()).status_code == 422
    query = "SELECT failures FROM second_factor WHERE workspace_id = :w AND status = 'active'"
    assert rows(query, w=ws.id)[0]["failures"] == 1
    assert ("second_factor.code", "denied") in actions(ws)
    assert resume(ws, phone.code()).status_code == 200
    assert rows(query, w=ws.id)[0]["failures"] == 0


def test_five_failures_lock_both_kinds_of_code(ws, superuser):
    phone = Phone(ws)
    for _ in range(3):
        resume(ws, phone.wrong())
    for _ in range(2):
        assert code_of(phone.start(recovery_code="nada-nada-nada")) == "invalid_code"
    assert state(ws)["locked_until"]
    assert ("second_factor.lock", "denied") in actions(ws)
    # El bloqueo está en la base: otro cliente, u otro proceso, lo respeta
    locked = resume(ws, phone.code())
    assert (locked.status_code, code_of(locked)) == (429, "code_locked")
    assert code_of(phone.start(recovery_code=phone.recovery_codes[0])) == "code_locked"

    shift(superuser, "UPDATE second_factor SET locked_until = now() WHERE workspace_id = :w", w=ws.id)
    assert state(ws)["locked_until"] is None
    # Terminado el bloqueo, un fallo empieza otra cuenta
    assert code_of(resume(ws, phone.wrong())) == "invalid_code"
    assert resume(ws, phone.code()).status_code == 200


def test_the_password_is_asked_again_with_limited_attempts(ws):
    phone = Phone(ws, activate=False)
    try:
        for _ in range(service.MAX_FAILURES):
            wrong = phone.start("otra frase larga")
            assert (wrong.status_code, code_of(wrong)) == (401, "invalid_password")
        assert phone.start().status_code == 429
    finally:
        service.limiter.reset(str(ws.user_id))
    assert ("second_factor.password", "denied") in actions(ws)
    assert phone.start().status_code == 201


def test_replacing_needs_the_current_code_or_a_recovery_code(ws):
    phone = Phone(ws)
    old_key, old_codes = phone.key, phone.recovery_codes
    assert phone.start().status_code == 422
    assert phone.start(code=phone.code(), recovery_code=old_codes[0]).status_code == 422
    # Mientras no se confirme el nuevo, el actual sigue sirviendo
    assert phone.start(code=phone.code()).status_code == 201
    assert resume(ws, phone.code()).status_code == 200
    ok(phone.confirm())
    assert resume(ws, phone.code(old_key)).status_code == 422
    assert resume(ws, phone.code()).status_code == 200
    assert phone.start(recovery_code=old_codes[1]).status_code == 422
    assert ("second_factor.replace", "ok") in actions(ws)


def test_a_recovery_code_works_once_however_it_is_typed(ws):
    phone = Phone(ws)
    code = phone.recovery_codes[0]
    assert phone.start(recovery_code=f" {code.upper().replace('-', ' ')} ").status_code == 201
    assert state(ws)["recovery_codes_left"] == 9
    assert phone.start(recovery_code=code).status_code == 422
    assert ("second_factor.recover", "ok") in actions(ws)


def test_local_reset(ws):
    case = Case(ws)
    order = case.approve(case.buy())
    command = [sys.executable, "-m", "app.identity.cli", "reset-second-factor", "--email"]
    done = subprocess.run([*command, ws.email.upper()], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert not state(ws)["active"]
    assert case.settings()["paused"] and case.get(order)["status"] == "prepared"
    assert code_of(post(ws, "/trading-control", kind="RESUME", code="123456")) == "second_factor_required"
    assert ("second_factor.reset", "ok") in actions(ws)
    assert subprocess.run([*command, "nadie@example.test"], capture_output=True, check=False).returncode != 0


def test_another_master_key_explains_why_the_codes_stopped(ws, monkeypatch):
    phone = Phone(ws)
    monkeypatch.setenv("MASTER_KEY_PASSWORD", "otra llave maestra ficticia")
    assert code_of(resume(ws, phone.code())) == "second_factor_unavailable"
    assert phone.start(recovery_code=phone.recovery_codes[0]).status_code == 201
    ok(phone.confirm())
    assert resume(ws, phone.code()).status_code == 200


def test_the_secret_and_the_codes_are_never_stored_or_logged(ws, rows, caplog):
    with caplog.at_level(logging.DEBUG):
        phone = Phone(ws)
        code = phone.code()
        resume(ws, code)
        resume(ws, code)
    kept = str(rows("SELECT * FROM second_factor WHERE workspace_id = :w", w=ws.id)) + audited(ws) + caplog.text
    kept += str(rows("SELECT * FROM recovery_code WHERE workspace_id = :w", w=ws.id))
    text = totp.as_text(phone.key)
    for secret in (text, phone.key.hex(), repr(phone.key)[2:-1], *phone.recovery_codes, f"'{code}'"):
        assert secret not in kept


def test_a_session_is_required(anonymous):
    assert new_client().get(f"{API}/second-factor").status_code == 401
    assert anonymous.post(f"{API}/second-factor", json={"password": "x"}).status_code == 401


@pytest.fixture(autouse=True)
def the_clock_only_moves_forward():
    before = clock.offset
    yield
    assert clock.offset >= before and datetime.now(UTC) + timedelta(seconds=clock.offset)
