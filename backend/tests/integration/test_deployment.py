"""Lo que se publica y lo que se registra (constitución, VII)."""

import io
import json
import logging
import os
import subprocess
from pathlib import Path

import pytest

from app.core.logging import JsonFormatter
from app.main import app
from tests.conftest import PASSWORD, new_client
from tests.ledger_api import API, create_account, record

ROOT = Path(__file__).parents[3]
NAMES = ("DB_SUPERUSER", "DB_APP", "DB_MIGRATOR", "DB_BACKUP", "BANXICO_TOKEN", "BACKUP_KEY")


@pytest.fixture(scope="module")
def compose():
    """La configuración de uso diario, sin los ajustes de prueba."""
    hidden = ("APP_PORT", "COMPOSE_FILE", "COMPOSE_PROJECT_NAME")
    env = {k: v for k, v in os.environ.items() if k not in hidden} | {f"INV_{n}": f"secreto-{n}" for n in NAMES}
    command = ["docker", "compose", "-f", "compose.yaml", "--profile", "*", "config", "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_only_the_app_is_published_and_only_on_this_mac(compose):
    published = {
        (name, p.get("host_ip"), p["published"]) for name, s in compose["services"].items() for p in s.get("ports", [])
    }
    assert published == {("app", "127.0.0.1", "8420")}
    assert not any(s.get("network_mode") or s.get("privileged") for s in compose["services"].values())


def test_the_database_has_no_way_out(compose):
    assert compose["networks"]["data"]["internal"] is True
    outbound = {name for name, s in compose["services"].items() if "outbound" in s["networks"]}
    assert outbound == {"app"}


def test_each_service_receives_only_its_secrets(compose):
    granted = {name: {s["source"] for s in service.get("secrets", [])} for name, service in compose["services"].items()}
    assert granted == {
        "database": {"db_superuser", "db_app", "db_migrator", "db_backup"},
        "migrate": {"db_migrator"}, "app": {"db_app", "banxico_token"},
        "backup": {"db_backup", "backup_key"}, "restore": {"db_superuser", "backup_key"},
    }
    environments = json.dumps([s.get("environment") for s in compose["services"].values()])
    assert "secreto-" not in environments


def test_logs_have_no_secrets_or_captured_data(ws, monkeypatch):
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    # El cliente de estas pruebas registra sus propias direcciones; no es parte de la aplicación
    handler.addFilter(lambda r: r.name != "httpx")
    logging.getLogger().addHandler(handler)
    try:
        client = new_client()
        client.post(f"{API}/session", json={"email": ws.email, "password": PASSWORD})
        client.post(f"{API}/session", json={"email": ws.email, "password": "clave-equivocada"})
        account = create_account(ws, "Alias privado")
        record(ws, account, "DEPOSIT", amount="98765.43", currency="MXN", note="nota privada")
        body = {"name": "x", "expires_at": "2027-06-01T00:00:00Z"}
        token = ws.client.post(f"{API}/api-tokens", json=body).json()["token"]
        client.get(f"{API}/instruments?q=busqueda-privada", headers={"Authorization": f"Bearer {token}"})
        client.get("/api/v1/ruta-privada")

        # Un error inesperado cuyo mensaje contiene datos
        def fail(*_):
            raise RuntimeError("nota privada 98765.43")

        monkeypatch.setattr("app.ledger.routes.accounts.every", fail)
        ws.client._transport.raise_server_exceptions = False
        assert ws.client.get(f"{API}/accounts").status_code == 500
    finally:
        logging.getLogger().removeHandler(handler)
    text = output.getvalue()
    assert text.count('"event": "request"') >= 8 and '"error": "RuntimeError"' in text
    private = [ws.email, PASSWORD, "clave-equivocada", "privad", "98765", token, client.cookies["session"],
               ws.client.cookies["session"], os.environ["DB_APP_PASSWORD"]]
    assert [p for p in private if p in text] == []


def test_the_api_does_not_publish_its_documentation():
    assert app.openapi_url is app.docs_url is None
