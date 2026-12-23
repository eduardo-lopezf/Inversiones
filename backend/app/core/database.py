"""Acceso a PostgreSQL. El espacio de trabajo se fija por transacción y RLS hace el resto (R8)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import secret, settings


class Base(DeclarativeBase):
    pass


def database_url(role: str) -> URL:
    s = settings()
    return URL.create("postgresql+psycopg", role, secret(f"db_{role}"), s.db_host, s.db_port, s.db_name)


@lru_cache
def engine() -> Engine:
    # hide_parameters evita que un error escriba importes o contraseñas en los registros
    return create_engine(database_url("app"), pool_pre_ping=True, hide_parameters=True)


def set_workspace(db: Session, workspace_id: uuid.UUID) -> None:
    db.execute(select(func.set_config("app.workspace_id", str(workspace_id), True)))


@contextmanager
def anonymous_tx() -> Iterator[Session]:
    """Transacción sin espacio: solo funciones de identidad y auditoría de accesos fallidos."""
    with Session(engine(), expire_on_commit=False) as db, db.begin():
        yield db


@contextmanager
def workspace_tx(workspace_id: uuid.UUID) -> Iterator[Session]:
    with anonymous_tx() as db:
        set_workspace(db, workspace_id)
        yield db
