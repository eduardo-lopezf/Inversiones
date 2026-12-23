import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.database import workspace_tx


@dataclass(frozen=True)
class Context:
    """Quién hace la solicitud y en qué espacio. Sale de la credencial, nunca de un parámetro."""

    user_id: uuid.UUID
    workspace_id: uuid.UUID
    session_id: uuid.UUID | None = None
    # Presente cuando entra un token de solo lectura en lugar de una persona
    token_id: uuid.UUID | None = None

    def tx(self) -> AbstractContextManager[Session]:
        return workspace_tx(self.workspace_id)
