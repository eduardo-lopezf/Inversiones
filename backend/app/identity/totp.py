"""Códigos temporales de 6 dígitos (RFC 6238 con SHA-1 y 30 segundos). Funciones puras (003, research.md R3)."""

import base64
import hashlib
import hmac
from urllib.parse import quote, urlencode

PERIOD = 30
DIGITS = 6
ISSUER = "Inversiones"


def derive_key(master: str, nonce: bytes) -> bytes:
    """La clave no se guarda: sale de la llave maestra del Keychain y de un número aleatorio por activación."""
    return hmac.digest(master.encode(), b"inversiones/totp/v1\0" + nonce, hashlib.sha256)[:20]


def key_id(master: str) -> str:
    """Identifica la llave maestra sin revelarla."""
    return hmac.digest(master.encode(), b"inversiones/key-id/v1", hashlib.sha256)[:8].hex()


def step_at(seconds: float) -> int:
    return int(seconds) // PERIOD


def code_at(key: bytes, step: int) -> str:
    digest = hmac.digest(key, step.to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 0x0F
    number = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def find_step(key: bytes, code: str, now: float, after: int) -> int | None:
    """El intervalo al que pertenece el código. Tolera uno de diferencia y nunca admite uno ya usado."""
    current = step_at(now)
    return next(
        (s for s in (current - 1, current, current + 1)
         if s > after and hmac.compare_digest(code_at(key, s).encode(), code.encode())),
        None,
    )


def as_text(key: bytes) -> str:
    return base64.b32encode(key).decode().rstrip("=")


def uri(key: bytes) -> str:
    """Lo que lee la aplicación de autenticación desde el código QR."""
    options = {"secret": as_text(key), "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD}
    return f"otpauth://totp/{quote(ISSUER)}?{urlencode(options)}"
