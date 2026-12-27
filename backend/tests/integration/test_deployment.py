"""Lo que se publica y lo que se registra (constitución, VII)."""

import ast
import io
import json
import logging
import os
import socket
import subprocess
from pathlib import Path

import pytest

from app.core.logging import JsonFormatter
from app.main import app
from tests.conftest import PASSWORD, new_client
from tests.ledger_api import API, create_account, record
from tests.trading_api import Case

ROOT = Path(__file__).parents[3]
NAMES = ("DB_SUPERUSER", "DB_APP", "DB_MIGRATOR", "DB_BACKUP", "BANXICO_TOKEN", "BACKUP_KEY", "MASTER_KEY")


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
        "migrate": {"db_migrator"}, "app": {"db_app", "banxico_token", "master_key"},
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


def imported(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {name.name for name in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {f"{node.module}.{name.name}" for name in node.names} | {node.module}
    return found


def test_only_banxico_uses_the_network():
    """Las órdenes no salen de la aplicación (FR-024)."""
    network = {"httpx", "requests", "socket", "urllib.request", "http.client", "aiohttp", "smtplib", "ssl",
               "websockets"}
    source = ROOT / "backend/app"
    users = {str(p.relative_to(source)) for p in source.rglob("*.py") if imported(p) & network}
    assert users == {"market_data/banxico.py"}
    for path in (source / "trading").glob("*.py"):
        assert not {name for name in imported(path) if "banxico" in name or "sources" in name or "subprocess" in name}


def test_a_complete_order_opens_no_connection(ws, monkeypatch):
    opened = []

    def refuse(_, address):
        opened.append(address)
        raise OSError("Sin red")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    case = Case(ws)
    case.rules()
    order = case.capture(case.approve(case.propose().json()["orders"][0]))
    assert case.fill(order, "19", "500", "23.75", "3.80")
    assert case.get(order)["status"] == "filled" and opened == []
