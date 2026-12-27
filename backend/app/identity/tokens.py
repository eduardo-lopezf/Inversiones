"""Tokens de Claude: hash, vencimiento, revocación y último uso (research.md R9 de 001 y R11 de 003).

Adaptado de Suivi-Bourse, packages/app/src/application/access_tokens.py (commit cf63343, licencia MIT).
Las operaciones permitidas parten de las reglas de Fintrack, backend/apps/core/authentication.py
(commit 7e340e3, licencia MIT). Cambios: consulta y, si el usuario lo permite, preparación de órdenes; vencimiento
obligatorio, lista de rutas permitidas en lugar de rutas bloqueadas, y cada acceso o rechazo queda en auditoría.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import DateTime, func, or_, select, text, update
from sqlalchemy.orm import Mapped, mapped_column
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Receive, Scope, Send

from app.audit import service as audit
from app.core.database import Base, anonymous_tx
from app.core.errors import Problem, invalid, not_found
from app.identity.context import Context
from app.identity.service import hash_token

PREFIX = "inv_"
MAX_LIFETIME = timedelta(days=366)
TOUCH_EVERY = timedelta(seconds=60)
# Únicas operaciones de un token. Coinciden con las que declaran apiToken en api.yaml; lo demás se rechaza
READABLE = {
    "/api/v1/portfolio": "read.portfolio",
    "/api/v1/income": "read.income",
    "/api/v1/accounts": "read.accounts",
    "/api/v1/transactions": "read.transactions",
    "/api/v1/reconciliations": "read.reconciliations",
    "/api/v1/instruments": "read.instruments",
    "/api/v1/contracts": "read.contracts",
    "/api/v1/payment-calendar": "read.payment_calendar",
    "/api/v1/interest": "read.interest",
    "/api/v1/trading-settings": "read.trading_settings",
    "/api/v1/orders": "read.orders",
    "/api/v1/order-proposal": "read.order_proposal",
}
# Los únicos POST, y solo con can_prepare. El servicio los audita con el token como autor
PREPARABLE = {"/api/v1/orders", "/api/v1/order-proposals"}
KNOWN_METHODS = {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}


class ApiToken(Base):
    __tablename__ = "api_token"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    name: Mapped[str]
    scope: Mapped[str] = mapped_column(default="read")
    can_prepare: Mapped[bool] = mapped_column(default=False)
    token_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def create(ctx: Context, name: str, expires_at: datetime, can_prepare: bool = False) -> tuple[ApiToken, str]:
    now = datetime.now(UTC)
    if not now < expires_at <= now + MAX_LIFETIME:
        raise invalid({"expires_at": "Debe ser una fecha futura, máximo a un año"})
    value = PREFIX + secrets.token_urlsafe(32)
    row = ApiToken(
        id=uuid.uuid4(), workspace_id=ctx.workspace_id, user_id=ctx.user_id, name=name, can_prepare=can_prepare,
        token_hash=hash_token(value), expires_at=expires_at,
    )
    with ctx.tx() as db:
        db.add(row)
        db.flush()
        db.refresh(row)
        audit.record(db, ctx, "api_token.create", row.id)
    return row, value


def every(ctx: Context) -> list[ApiToken]:
    with ctx.tx() as db:
        return list(db.scalars(select(ApiToken).order_by(ApiToken.created_at.desc(), ApiToken.id)))


def revoke(ctx: Context, token_id: uuid.UUID) -> None:
    with ctx.tx() as db:
        found = db.execute(
            update(ApiToken).where(ApiToken.id == token_id, ApiToken.revoked_at.is_(None))
            .values(revoked_at=func.now()).returning(ApiToken.id)
        ).first()
        if found is None:
            raise not_found("el token")
        audit.record(db, ctx, "api_token.revoke", token_id)


def presented(scope: Scope) -> bool:
    """La solicitud trae su propia credencial: se juzga por el token, nunca por la cookie."""
    return scope["path"].startswith("/api/") and any(name == b"authorization" for name, _ in scope["headers"])


def _authorize(header: str, method: str, path: str) -> Context:
    scheme, _, value = header.partition(" ")
    found = None
    if scheme.lower() == "bearer" and value.startswith(PREFIX):
        with anonymous_tx() as db:
            query = text("SELECT * FROM resolve_api_token(:h)")
            found = db.execute(query, {"h": hash_token(value)}).mappings().first()
    if found is None:
        raise Problem(401, "invalid_token", "El token no es válido, venció o fue revocado")

    ctx = Context(found["user_id"], found["workspace_id"], token_id=found["token_id"])
    action = READABLE.get(path) if method == "GET" else None
    preparing = method == "POST" and path in PREPARABLE
    allowed = action is not None or (preparing and found["can_prepare"] is True)
    with ctx.tx() as db:
        if action:
            audit.record(db, ctx, action)
        elif not allowed:
            # Sin la ruta: es texto que elige quien llama
            verb = method.lower() if method in KNOWN_METHODS else "other"
            audit.record(db, ctx, f"denied.{verb}", outcome="denied")
        stale = or_(ApiToken.last_used_at.is_(None), ApiToken.last_used_at < func.now() - TOUCH_EVERY)
        db.execute(
            update(ApiToken).where(ApiToken.id == ctx.token_id, stale).values(last_used_at=func.now())
            .execution_options(synchronize_session=False)
        )
    if not allowed:
        if preparing:
            raise Problem(403, "prepare_not_allowed", "Este acceso no permite preparar órdenes")
        if found["can_prepare"]:
            raise Problem(403, "not_allowed", "Este acceso solo permite consultar y preparar órdenes")
        raise Problem(403, "read_only_token", "Este acceso solo permite consultar")
    return ctx


class TokenGate:
    """Antes de llegar a una ruta, comprueba que el token pueda usarla."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and presented(scope):
            header = dict(scope["headers"])[b"authorization"].decode("latin-1")
            try:
                ctx = await run_in_threadpool(_authorize, header, scope["method"], scope["path"])
            except Problem as problem:
                return await problem.response()(scope, receive, send)
            scope.setdefault("state", {})["context"] = ctx
        await self.app(scope, receive, send)
