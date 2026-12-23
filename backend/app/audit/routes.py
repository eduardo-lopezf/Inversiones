import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from app.audit import service
from app.identity.dependencies import CurrentContext

router = APIRouter()


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_type: str
    actor_id: uuid.UUID | None
    action: str
    target: uuid.UUID | None
    outcome: str
    occurred_at: datetime


@router.get("/audit-events")
def list_events(ctx: CurrentContext, limit: Annotated[int, Query(ge=1, le=200)] = 100) -> list[EventOut]:
    with ctx.tx() as db:
        return [EventOut.model_validate(e) for e in service.recent(db, limit)]
