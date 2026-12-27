"""Segundo factor: activación, verificación de un solo uso, bloqueo y recuperación (003, research.md R3)."""

import secrets
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import segno
from pydantic import StringConstraints
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import secret
from app.core.database import anonymous_tx, set_workspace
from app.core.errors import Problem, invalid
from app.identity import totp
from app.identity.context import Context
from app.identity.models import RecoveryCode, SecondFactor
from app.identity.service import MAX_FAILURES, check_password, hash_token, normalize_email

Code = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]

ACTIVATION = timedelta(minutes=10)
LOCK = timedelta(minutes=15)
RECOVERY_CODES = 10
# Sin letras ni números que se confundan al copiarlos a mano
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

# Un intento a la vez: si no, varios simultáneos se comprobarían antes de contar el primero.
# Basta con un solo proceso, como el limitador del inicio de sesión
_attempt = threading.Lock()


def clock() -> float:
    return time.time()


class CodeRejected(Problem):
    def __init__(self, factor_id: uuid.UUID, field: str):
        super().__init__(
            422, "invalid_code", "El código no es correcto o ya se usó",
            "Espera el siguiente código de tu aplicación e inténtalo de nuevo.",
            {field: "Código incorrecto o ya usado"},
        )
        self.factor_id = factor_id


@dataclass(frozen=True)
class Used:
    factor_id: uuid.UUID
    step: int


@contextmanager
def guarded_tx(ctx: Context) -> Iterator[Session]:
    """Transacción que comprueba un código. Si el código falla, se revierte todo y el fallo se cuenta aparte."""
    with _attempt:
        try:
            with ctx.tx() as db:
                yield db
        except CodeRejected as rejected:
            _count_failure(ctx, rejected.factor_id)
            raise


def _count_failure(ctx: Context, factor_id: uuid.UUID) -> None:
    with ctx.tx() as db:
        factor = db.get(SecondFactor, factor_id, with_for_update=True)
        # Un bloqueo que ya terminó empieza otra cuenta
        failures = 1 if factor.locked_until else factor.failures + 1
        factor.failures, factor.locked_until = failures, None
        audit.record(db, ctx, "second_factor.code", factor_id, "denied")
        if failures >= MAX_FAILURES:
            factor.locked_until = datetime.now(UTC) + LOCK
            audit.record(db, ctx, "second_factor.lock", factor_id, "denied")


def _find(db: Session, ctx: Context, status: str) -> SecondFactor | None:
    query = select(SecondFactor).where(SecondFactor.user_id == ctx.user_id, SecondFactor.status == status)
    return db.scalar(query.with_for_update())


def _check_lock(factor: SecondFactor) -> None:
    if factor.locked_until and factor.locked_until > datetime.now(UTC):
        raise Problem(429, "code_locked", "Demasiados códigos incorrectos. Espera 15 minutos")


def _accept(factor: SecondFactor) -> None:
    factor.failures, factor.locked_until = 0, None


def _spend(factor: SecondFactor, code: str) -> Used:
    _check_lock(factor)
    master = secret("master_key")
    if factor.key_id != totp.key_id(master):
        raise Problem(
            409, "second_factor_unavailable", "La llave de esta Mac cambió y tus códigos dejaron de funcionar",
            "Activa el segundo factor de nuevo con un código de recuperación.",
        )
    step = totp.find_step(totp.derive_key(master, factor.nonce), code, clock(), factor.last_step)
    if step is None:
        raise CodeRejected(factor.id, "code")
    factor.last_step = step
    _accept(factor)
    return Used(factor.id, step)


def use_code(db: Session, ctx: Context, code: str | None) -> Used:
    """Gasta un código dentro de la operación que autoriza. Solo dentro de guarded_tx."""
    factor = _find(db, ctx, "active")
    if factor is None:
        raise Problem(
            409, "second_factor_required", "Primero activa tu segundo factor", "Hazlo en Configuración."
        )
    if code is None:
        raise Problem(422, "code_required", "Este cambio necesita tu código de 6 dígitos",
                      fields={"code": "Escribe el código de tu aplicación"})
    return _spend(factor, code)


def _use_recovery(db: Session, factor: SecondFactor, value: str) -> None:
    _check_lock(factor)
    normalized = "".join(c for c in value.lower() if c.isalnum())
    row = db.scalar(select(RecoveryCode).where(
        RecoveryCode.second_factor_id == factor.id, RecoveryCode.used_at.is_(None),
        RecoveryCode.code_hash == hash_token(normalized),
    ))
    if row is None:
        raise CodeRejected(factor.id, "recovery_code")
    row.used_at = datetime.now(UTC)
    _accept(factor)


def state(ctx: Context) -> dict:
    with ctx.tx() as db:
        query = select(SecondFactor).where(SecondFactor.user_id == ctx.user_id, SecondFactor.status == "active")
        factor = db.scalar(query)
        left = 0 if factor is None else db.scalar(
            select(func.count()).select_from(RecoveryCode)
            .where(RecoveryCode.second_factor_id == factor.id, RecoveryCode.used_at.is_(None))
        )
    locked = factor.locked_until if factor else None
    return {
        "active": factor is not None, "activated_at": factor and factor.activated_at,
        "locked_until": locked if locked and locked > datetime.now(UTC) else None, "recovery_codes_left": left,
    }


def start(ctx: Context, password: str, code: str | None, recovery_code: str | None) -> dict:
    check_password(ctx, password)
    with guarded_tx(ctx) as db:
        if active := _find(db, ctx, "active"):
            if (code is None) == (recovery_code is None):
                raise invalid({"code": "Escribe tu código actual o uno de recuperación"})
            if code is not None:
                _spend(active, code)
            else:
                _use_recovery(db, active, recovery_code)
                audit.record(db, ctx, "second_factor.recover", active.id)
        if unfinished := _find(db, ctx, "pending"):
            unfinished.status = "replaced"
        # El índice solo admite uno pendiente
        db.flush()
        master, nonce = secret("master_key"), secrets.token_bytes(32)
        factor = SecondFactor(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, user_id=ctx.user_id, nonce=nonce,
            key_id=totp.key_id(master), status="pending", last_step=0, failures=0,
        )
        db.add(factor)
        db.flush()
        db.refresh(factor)
        key = totp.derive_key(master, nonce)
        matrix = segno.make(totp.uri(key), micro=False, error="m").matrix
        return {
            "secret": totp.as_text(key), "qr": ["".join(map(str, row)) for row in matrix],
            "expires_at": factor.created_at + ACTIVATION,
        }


def _new_recovery_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def confirm(ctx: Context, code: str) -> list[str]:
    with guarded_tx(ctx) as db:
        factor = _find(db, ctx, "pending")
        if factor is None or factor.created_at + ACTIVATION <= datetime.now(UTC):
            raise Problem(409, "activation_expired", "La activación venció. Empieza de nuevo")
        _spend(factor, code)
        previous = _find(db, ctx, "active")
        if previous:
            previous.status = "replaced"
            db.flush()
        factor.status, factor.activated_at = "active", datetime.now(UTC)
        codes = [_new_recovery_code() for _ in range(RECOVERY_CODES)]
        db.add_all(
            RecoveryCode(
                id=uuid.uuid4(), workspace_id=ctx.workspace_id, second_factor_id=factor.id,
                code_hash=hash_token(value.replace("-", "")),
            )
            for value in codes
        )
        audit.record(db, ctx, "second_factor.replace" if previous else "second_factor.activate", factor.id)
        return codes


def reset(email: str) -> None:
    """Para quien perdió su teléfono y sus códigos de recuperación. Solo desde esta Mac: no tiene ruta en la API."""
    from app.trading.controls import record_local_pause

    with anonymous_tx() as db:
        query = text("SELECT * FROM find_login(:email)")
        found = db.execute(query, {"email": normalize_email(email)}).mappings().first()
        if found is None:
            raise ValueError("No existe un usuario con ese correo")
        set_workspace(db, found["workspace_id"])
        db.execute(
            update(SecondFactor)
            .where(SecondFactor.user_id == found["user_id"], SecondFactor.status != "replaced")
            .values(status="replaced")
        )
        record_local_pause(db, found["workspace_id"])
        audit.record_system(db, found["workspace_id"], "second_factor.reset")
