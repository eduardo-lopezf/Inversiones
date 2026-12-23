import uuid

from fastapi import APIRouter, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.evidence import service
from app.identity.dependencies import CurrentContext

router = APIRouter()


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    media_type: str
    size_bytes: int
    original_name: str


@router.post("/evidence", status_code=201)
def upload(ctx: CurrentContext, file: UploadFile) -> EvidenceOut:
    return EvidenceOut.model_validate(service.save(ctx, file.filename, file.file.read(service.MAX_BYTES + 1)))


@router.get("/evidence/{id}")
def download(ctx: CurrentContext, id: uuid.UUID) -> FileResponse:
    saved, path = service.find(ctx, id)
    return FileResponse(path, media_type=saved.media_type, filename=saved.original_name)
