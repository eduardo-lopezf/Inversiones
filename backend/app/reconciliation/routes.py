import uuid

from fastapi import APIRouter

from app.identity.dependencies import CurrentContext
from app.reconciliation import service
from app.reconciliation.schemas import ReconciliationInput, ReconciliationOut

router = APIRouter()


@router.get("/reconciliations")
def list_reconciliations(ctx: CurrentContext) -> list[ReconciliationOut]:
    with ctx.tx() as db:
        return service.every(db)


@router.post("/reconciliations", status_code=201)
def create(ctx: CurrentContext, data: ReconciliationInput) -> ReconciliationOut:
    return service.create(ctx, data)


@router.post("/reconciliations/{id}/recalculate")
def recalculate(ctx: CurrentContext, id: uuid.UUID) -> ReconciliationOut:
    return service.recalculate(ctx, id)
