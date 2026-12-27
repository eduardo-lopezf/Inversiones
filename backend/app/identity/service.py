"""Contraseñas Argon2id y sesiones opacas (research.md R9)."""

import hashlib
import secrets
import threading
import time
import uuid
from collections import OrderedDict
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import text, update

from app.audit import service as audit
from app.core.database import anonymous_tx
from app.core.errors import Problem
from app.identity.context import Context
from app.identity.models import UserSession

SESSION_LIFETIME = timedelta(hours=12)
MIN_PASSWORD = 12
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60

hasher = PasswordHasher()
# Iguala el tiempo de respuesta cuando el usuario no existe
_DUMMY_HASH = hasher.hash(secrets.token_urlsafe(16))


class FailureLimiter:
    """Cuenta fallos por correo en memoria: basta con un solo proceso."""

    def __init__(self, max_keys: int = 1000):
        self._failures: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def blocked(self, key: str) -> bool:
        with self._lock:
            recent = [t for t in self._failures.get(key, []) if t > time.monotonic() - FAILURE_WINDOW]
            return len(recent) >= MAX_FAILURES

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            recent = [t for t in self._failures.pop(key, []) if t > now - FAILURE_WINDOW]
            self._failures[key] = [*recent, now]
            while len(self._failures) > self._max_keys:
                self._failures.popitem(last=False)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


limiter = FailureLimiter()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except VerificationError, InvalidHashError:
        return False


def login(email: str, password: str) -> tuple[str, datetime]:
    email = normalize_email(email)
    if limiter.blocked(email):
        raise Problem(429, "too_many_attempts", "Demasiados intentos. Espera 15 minutos")

    with anonymous_tx() as db:
        found = db.execute(text("SELECT * FROM find_login(:email)"), {"email": email}).mappings().first()
    valid = _password_matches(found["password_hash"] if found else _DUMMY_HASH, password)
    if not found or not valid:
        limiter.fail(email)
        with anonymous_tx() as db:
            audit.record_failed_login(db)
        raise Problem(401, "invalid_credentials", "Correo o contraseña incorrectos")

    limiter.reset(email)
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + SESSION_LIFETIME
    ctx = Context(found["user_id"], found["workspace_id"], uuid.uuid4())
    with ctx.tx() as db:
        db.add(
            UserSession(
                id=ctx.session_id, workspace_id=ctx.workspace_id, user_id=ctx.user_id,
                token_hash=hash_token(token), expires_at=expires_at,
            )
        )
        audit.record(db, ctx, "session.login")
    return token, expires_at


def check_password(ctx: Context, password: str) -> None:
    """Vuelve a pedir la contraseña a quien ya inició sesión, con el mismo límite de intentos."""
    key = str(ctx.user_id)
    if limiter.blocked(key):
        raise Problem(429, "too_many_attempts", "Demasiados intentos. Espera 15 minutos")
    with ctx.tx() as db:
        password_hash = db.scalar(text("SELECT find_password_hash(:u)"), {"u": ctx.user_id})
    if not _password_matches(password_hash or _DUMMY_HASH, password) or not password_hash:
        limiter.fail(key)
        with ctx.tx() as db:
            audit.record(db, ctx, "second_factor.password", outcome="denied")
        raise Problem(401, "invalid_password", "La contraseña no es correcta")
    limiter.reset(key)


def resolve(token: str) -> Context | None:
    with anonymous_tx() as db:
        found = db.execute(text("SELECT * FROM resolve_session(:h)"), {"h": hash_token(token)}).mappings().first()
    return Context(found["user_id"], found["workspace_id"], found["session_id"]) if found else None


def logout(ctx: Context) -> None:
    with ctx.tx() as db:
        db.execute(update(UserSession).where(UserSession.id == ctx.session_id).values(revoked_at=datetime.now(UTC)))
        audit.record(db, ctx, "session.logout")
