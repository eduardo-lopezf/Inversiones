"""Auditoría de solo inserción. Registra acciones e identificadores, nunca importes ni texto capturado."""

import uuid

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.identity.context import Context


def record(db: Session, ctx: Context, action: str, target: uuid.UUID | None = None, outcome: str = "ok") -> None:
    db.execute(
        insert(AuditEvent).values(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, 
            actor_type="api_token" if ctx.token_id else "user", actor_id=ctx.token_id or ctx.user_id,
            action=action, target=target, outcome=outcome,
        )
    )


def record_system(db: Session, workspace_id: uuid.UUID, action: str) -> None:
    """Lo que hace un comando local, sin una sesión."""
    db.execute(
        insert(AuditEvent).values(
            id=uuid.uuid4(), workspace_id=workspace_id, actor_type="system", action=action, outcome="ok")
    )


def record_failed_login(db: Session) -> None:
    db.execute(
        insert(AuditEvent).values(id=uuid.uuid4(), actor_type="system", action="session.login", outcome="denied")
    )


def recent(db: Session, limit: int) -> list[AuditEvent]:
    query = select(AuditEvent).order_by(AuditEvent.occurred_at.desc(), AuditEvent.id).limit(limit)
    return list(db.scalars(query))
