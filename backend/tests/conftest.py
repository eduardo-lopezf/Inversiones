"""Pruebas contra PostgreSQL real, con los mismos roles que producción. scripts/test.sh levanta la base."""

import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest

if "DB_PORT" not in os.environ:
    pytest.exit("Falta la base de pruebas. Ejecuta ./scripts/test.sh", returncode=2)
else:
    _evidence = tempfile.TemporaryDirectory()
    os.environ["EVIDENCE_DIR"] = _evidence.name

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from app.core.config import settings
from app.identity.cli import create_user
from app.main import app

BACKEND = Path(__file__).parent.parent
ORIGIN = "http://127.0.0.1:8420"
PASSWORD = "una frase ficticia larga"


@dataclass
class Workspace:
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    client: TestClient


@pytest.fixture(scope="session", autouse=True)
def migrated():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
def superuser(migrated):
    """Conexión que ignora RLS, solo para comprobar lo que quedó guardado."""
    s = settings()
    url = URL.create(
        "postgresql+psycopg", "postgres", os.environ["DB_SUPERUSER_PASSWORD"], s.db_host, s.db_port, s.db_name
    )
    engine = create_engine(url)
    yield engine
    engine.dispose()


def new_client() -> TestClient:
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})


@pytest.fixture
def make_workspace(migrated):
    def make() -> Workspace:
        email = f"{uuid.uuid4().hex}@example.test"
        user_id, workspace_id = create_user(email, PASSWORD)
        client = new_client()
        response = client.post("/api/v1/session", json={"email": email, "password": PASSWORD})
        assert response.status_code == 204, response.text
        return Workspace(workspace_id, user_id, email, client)

    return make


@pytest.fixture
def ws(make_workspace) -> Workspace:
    return make_workspace()


@pytest.fixture
def other(make_workspace) -> Workspace:
    return make_workspace()


@pytest.fixture
def anonymous() -> TestClient:
    return new_client()


@pytest.fixture
def rows(superuser):
    def query(sql: str, **params):
        with superuser.connect() as connection:
            return [dict(r) for r in connection.execute(text(sql), params).mappings()]

    return query
