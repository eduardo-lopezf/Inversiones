"""Deja constancia de lo rechazado, aunque la operación completa se revierta."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from app.audit import service as audit
from app.core.errors import Problem
from app.identity.context import Context


@contextmanager
def audited(ctx: Context, action: str, target: uuid.UUID | None = None) -> Iterator[None]:
    try:
        yield
    except Problem as problem:
        # Un dato mal escrito o una orden que no existe no son un rechazo de los controles
        if problem.code not in ("invalid_data", "not_found"):
            with ctx.tx() as db:
                audit.record(db, ctx, action, target, "denied")
        raise
