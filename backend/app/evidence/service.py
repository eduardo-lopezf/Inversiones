"""Guarda archivos como evidencia. Nunca se interpretan: solo se comprueba su firma (research.md R13)."""

import hashlib
import os
import tempfile
import uuid
from collections.abc import Iterable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import settings
from app.core.errors import Problem, not_found
from app.evidence.models import Evidence
from app.identity.context import Context

MAX_BYTES = 10 * 1024 * 1024
SIGNATURES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"%PDF-": "application/pdf"}


def _media_type(content: bytes) -> str:
    for signature, media_type in SIGNATURES.items():
        if content.startswith(signature):
            return media_type
    raise Problem(415, "unsupported_file", "Solo se admiten imágenes PNG o JPEG y archivos PDF")


def _clean_name(name: str | None) -> str:
    """El nombre solo se muestra; jamás forma parte de una ruta."""
    last = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in last if c.isprintable()).strip(" .")[-120:] or "evidencia"


def _path(workspace_id: uuid.UUID, sha256: str) -> Path:
    return settings().evidence_dir / str(workspace_id) / sha256


def _write(path: Path, content: bytes) -> None:
    """Escribe en un temporal y lo renombra, para que un corte no deje un archivo incompleto."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def save(ctx: Context, name: str | None, content: bytes) -> Evidence:
    if len(content) > MAX_BYTES:
        raise Problem(413, "file_too_large", "El archivo supera el máximo de 10 MB")
    media_type = _media_type(content)
    sha256 = hashlib.sha256(content).hexdigest()
    # Primero el archivo: si falla la base queda un archivo sin usar, nunca un registro sin archivo
    _write(_path(ctx.workspace_id, sha256), content)
    with ctx.tx() as db:
        values = {
            "id": uuid.uuid4(), "workspace_id": ctx.workspace_id, "sha256": sha256, "media_type": media_type,
            "size_bytes": len(content), "original_name": _clean_name(name),
        }
        db.execute(insert(Evidence).values(values).on_conflict_do_nothing(index_elements=["workspace_id", "sha256"]))
        saved = db.scalars(select(Evidence).where(Evidence.sha256 == sha256)).one()
        if saved.id == values["id"]:
            audit.record(db, ctx, "evidence.create", saved.id)
        return saved


def find(ctx: Context, evidence_id: uuid.UUID) -> tuple[Evidence, Path]:
    with ctx.tx() as db:
        saved = db.get(Evidence, evidence_id)
        if saved is None:
            raise not_found("la evidencia")
        path = _path(ctx.workspace_id, saved.sha256)
        if not path.is_file():
            raise Problem(404, "file_missing", "El archivo de esta evidencia ya no está disponible")
        audit.record(db, ctx, "evidence.download", saved.id)
        return saved, path


def all_visible(db: Session, ids: Iterable[uuid.UUID]) -> bool:
    ids = set(ids)
    return len(set(db.scalars(select(Evidence.id).where(Evidence.id.in_(ids))))) == len(ids)
