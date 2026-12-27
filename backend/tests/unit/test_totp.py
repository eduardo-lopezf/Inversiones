"""Vectores del RFC 6238 y derivación de la clave."""

import pytest

from app.identity.totp import as_text, code_at, derive_key, find_step, key_id, step_at, uri

RFC = b"12345678901234567890"
MASTER = "llave maestra ficticia"


@pytest.mark.parametrize(
    ("seconds", "code"),
    [(59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")],
)
def test_rfc_vectors(seconds, code):
    assert code_at(RFC, step_at(seconds)) == code


@pytest.mark.parametrize(("distance", "accepted"), [(-2, False), (-1, True), (0, True), (1, True), (2, False)])
def test_tolerates_one_interval(distance, accepted):
    now, step = 1111111109, step_at(1111111109) + distance
    assert find_step(RFC, code_at(RFC, step), now, after=0) == (step if accepted else None)


def test_a_used_interval_and_the_previous_ones_are_rejected():
    now = 1111111109
    step = step_at(now)
    assert find_step(RFC, code_at(RFC, step), now, after=step) is None
    assert find_step(RFC, code_at(RFC, step - 1), now, after=step) is None
    assert find_step(RFC, code_at(RFC, step + 1), now, after=step) == step + 1


def test_each_activation_and_each_master_key_have_their_own_secret():
    keys = {derive_key(m, n) for m in (MASTER, "otra") for n in (bytes(32), b"\1" * 32)}
    assert len(keys) == 4 and {len(k) for k in keys} == {20}
    assert derive_key(MASTER, bytes(32)) == derive_key(MASTER, bytes(32))
    assert key_id(MASTER) != key_id("otra") and len(key_id(MASTER)) == 16


def test_the_authenticator_receives_the_secret_and_nothing_personal():
    assert as_text(RFC) == "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert uri(RFC) == ("otpauth://totp/Inversiones?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&issuer=Inversiones"
                        "&algorithm=SHA1&digits=6&period=30")
