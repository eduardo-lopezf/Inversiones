"""Configuración por variables de entorno; los secretos llegan como archivos de Compose."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def secret(name: str) -> str:
    """Lee /run/secrets/<name>; las pruebas usan <NAME>_PASSWORD."""
    path = Path("/run/secrets") / name
    if path.is_file():
        return path.read_text().strip()
    value = os.environ.get(f"{name.upper()}_PASSWORD")
    if not value:
        raise RuntimeError(f"Falta el secreto {name}")
    return value


def optional_secret(name: str) -> str | None:
    """Como secret(), para integraciones que el usuario puede no configurar."""
    path = Path("/run/secrets") / name
    value = path.read_text() if path.is_file() else os.environ.get(name.upper(), "")
    return value.strip() or None


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    static_dir: Path | None
    evidence_dir: Path
    allowed_origins: frozenset[str]
    cookie_secure: bool


@lru_cache
def settings() -> Settings:
    port = os.environ.get("APP_PORT", "8420")
    static = os.environ.get("STATIC_DIR")
    return Settings(
        db_host=os.environ.get("DB_HOST", "127.0.0.1"),
        db_port=int(os.environ.get("DB_PORT", "5432")),
        db_name=os.environ.get("DB_NAME", "inversiones"),
        static_dir=Path(static) if static else None,
        evidence_dir=Path(os.environ.get("EVIDENCE_DIR", "/srv/evidence")),
        allowed_origins=frozenset({f"http://127.0.0.1:{port}", f"http://localhost:{port}"}),
        # En local no hay HTTPS; al desplegar en un servidor debe activarse
        cookie_secure=os.environ.get("COOKIE_SECURE", "false") == "true",
    )
