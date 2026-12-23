"""Respaldo y restauración con los scripts reales, en un proyecto de Compose y un Keychain desechables (SC-008)."""

import os
import secrets
import shutil
import subprocess
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parents[3]
PROJECT = "inversiones-test-backup"
PORT = 8423
ORIGIN = f"http://127.0.0.1:{PORT}"
PASSWORD = "una frase ficticia larga"
PNG = b"\x89PNG\r\n\x1a\n" + b"evidencia ficticia"
SECRETS = ("db-superuser", "db-app", "db-migrator", "db-backup")

pytestmark = pytest.mark.skipif("BACKUP_TESTS" not in os.environ, reason="scripts/test.sh las ejecuta aparte")


class Installation:
    """Una instalación completa y desechable, manejada como lo haría el usuario."""

    def __init__(self, folder: Path):
        self.backups = folder / "respaldos"
        self.keychain = folder / "prueba.keychain-db"
        values = {name: secrets.token_hex(16) for name in SECRETS}
        self.env = {
            **os.environ, "COMPOSE_PROJECT_NAME": PROJECT, "COMPOSE_FILE": "compose.yaml:compose.test.yaml",
            "APP_PORT": str(PORT), "INVERSIONES_KEYCHAIN": str(self.keychain),
            "INVERSIONES_BACKUP_DIR": str(self.backups), "INV_BANXICO_TOKEN": "",
            **{f"INV_{name.upper().replace('-', '_')}": value for name, value in values.items()},
        }
        subprocess.run(["security", "create-keychain", "-p", "prueba", self.keychain], check=True)
        for name, value in values.items():
            subprocess.run(["security", "add-generic-password", "-a", "inversiones", "-s",
                            f"investment-platform/{name}", "-w", value, self.keychain], check=True)

    def run(self, *command, stdin="", check=True, **env) -> subprocess.CompletedProcess:
        result = subprocess.run(command, cwd=ROOT, env={**self.env, **env}, input=stdin, text=True, capture_output=True)
        if check:
            assert result.returncode == 0, result.stdout + result.stderr
        return result

    def compose(self, *arguments, **options):
        return self.run("docker", "compose", *arguments, **options)

    def script(self, name, *arguments, **options):
        return self.run(f"./scripts/{name}.sh", *map(str, arguments), **options)

    def files(self) -> list[Path]:
        return sorted(self.backups.glob("*"))

    def login(self, email) -> httpx.Client:
        client = httpx.Client(base_url=f"{ORIGIN}/api/v1", headers={"Origin": ORIGIN}, timeout=30)
        client.post("/session", json={"email": email, "password": PASSWORD}).raise_for_status()
        return client


def ok(response):
    assert response.is_success, response.text
    return response.json()


def record(client, account, type_, day, **fields):
    body = {"account_id": account, "type": type_, "trade_date": day, **fields}
    draft = ok(client.post("/transaction-drafts", json=body))
    return ok(client.post(f"/transaction-drafts/{draft['id']}/confirm", json={}))


def state(client) -> dict:
    """Lo que el usuario ve: cifras, movimientos, conciliaciones y el contenido de cada evidencia."""
    paths = ("/portfolio?as_of=2026-01-09", "/transactions", "/accounts", "/instruments", "/reconciliations",
             "/income?from=2026-01-01&to=2026-01-31")
    seen = {path: ok(client.get(path)) for path in paths}
    ids = {e for t in seen["/transactions"]["items"] for e in t["evidence_ids"]}
    return {**seen, "evidence": {e: client.get(f"/evidence/{e}").content for e in ids}}


@pytest.fixture(scope="module")
def installation(tmp_path_factory):
    place = Installation(tmp_path_factory.mktemp("instalacion"))
    try:
        place.compose("--profile", "tools", "down", "-v")
        place.compose("up", "-d", "--wait", "app")
        yield place
    finally:
        place.compose("--profile", "tools", "down", "-v", check=False)
        subprocess.run(["security", "delete-keychain", place.keychain], check=False)


@pytest.fixture(scope="module")
def saved(installation):
    """Una cuenta con movimientos, evidencia, precio y conciliación, ya respaldada."""
    email = f"{uuid.uuid4().hex}@example.test"
    installation.compose("run", "--rm", "-T", "migrate", "python", "-m", "app.identity.cli", "create-user", "--email",
                         email, stdin=PASSWORD + "\n")
    client = installation.login(email)
    account = ok(client.post("/accounts", json={"institution_code": "BANAMEX", "alias": "Bolsa"}))["id"]
    etf = ok(client.post("/instruments", json={"name": "ETF Ñandú"}))["id"]
    listing = ok(client.post(f"/instruments/{etf}/listings",
                             json={"market": "SIC", "ticker": "REF", "currency": "MXN"}))["id"]
    evidence = ok(client.post("/evidence", files={"file": ("a.png", PNG, "image/png")}))["id"]
    record(client, account, "OPENING", "2026-01-02", listing_id=listing, quantity="10", opening_cost="1000",
           currency="MXN", amount="5000")
    record(client, account, "BUY", "2026-01-05", listing_id=listing, quantity="5", unit_price="120", fee="1.50",
           vat="0.24", note="nota privada", evidence_ids=[evidence])
    record(client, account, "DIVIDEND", "2026-01-07", listing_id=listing, currency="MXN", amount="20", withholding="2")
    ok(client.post("/prices", json={"listing_id": listing, "price_date": "2026-01-09", "value": "130",
                                    "source": "Bancanet"}))
    ok(client.post("/reconciliations", json={
        "account_id": account, "as_of": "2026-01-09", "cash": [{"currency": "MXN", "total": "1"}],
        "securities": [{"listing_id": listing, "quantity": "15"}]}))
    before = state(client)
    assert before["evidence"] == {evidence: PNG}
    result = installation.script("backup")
    [file] = installation.files()
    return {"client": client, "email": email, "account": account, "before": before, "file": file,
            "output": result.stdout}


def test_the_backup_is_encrypted_private_and_warns_about_the_key(installation, saved):
    content = saved["file"].read_bytes()
    assert content.startswith(b"age-encryption.org/v1")
    assert b"nota privada" not in content and b"PNG" not in content
    assert saved["file"].stat().st_mode & 0o077 == 0
    assert "1 cuenta(s), 3 movimiento(s) y 1 evidencia(s)" in saved["output"]
    assert "backup-key.sh" in saved["output"] and "AGE-SECRET" not in saved["output"]


def test_restore_check_is_identical_and_leaves_nothing(installation, saved):
    result = installation.script("restore-check")
    assert "Idéntico al original" in result.stdout and "La restauración funciona" in result.stdout
    label = f"label=com.docker.compose.project={PROJECT}-restore-check"
    assert installation.run("docker", "ps", "-aq", "--filter", label).stdout == ""
    assert installation.run("docker", "volume", "ls", "-q", "--filter", label).stdout == ""
    assert state(saved["client"]) == saved["before"]


@pytest.mark.parametrize("damage", ["bit", "truncated", "not-a-backup"])
def test_a_damaged_file_is_rejected_without_touching_the_data(installation, saved, tmp_path, damage):
    content = bytearray(saved["file"].read_bytes())
    if damage == "bit":
        content[len(content) // 2] ^= 1
    elif damage == "truncated":
        del content[-40:]
    else:
        content = bytearray(b"hola")
    file = tmp_path / "alterado.age"
    file.write_bytes(content)
    for script in ("restore-check", "restore"):
        result = installation.script(script, file, stdin="RESTAURAR\n", check=False)
        assert result.returncode != 0 and "dañado" in result.stderr
    assert state(saved["client"]) == saved["before"]


def test_another_key_cannot_open_it(installation, saved, tmp_path):
    keychain = tmp_path / "otra.keychain-db"
    shutil.copy(installation.keychain, keychain)
    other = installation.run("docker", "run", "--rm", "inversiones-app", "age-keygen").stdout
    key = next(line for line in other.splitlines() if line.startswith("AGE-SECRET-KEY-"))
    subprocess.run(["security", "unlock-keychain", "-p", "prueba", keychain], check=True)
    env = {"INVERSIONES_KEYCHAIN": str(keychain)}
    try:
        refused = installation.script("backup-key", "--import", stdin=f"{key}\nno\n", check=False, **env)
        assert refused.returncode != 0 and "Sin cambios" in refused.stdout
        imported = installation.script("backup-key", "--import", stdin=f"{key}\nREEMPLAZAR\n", **env)
        assert key not in imported.stdout + imported.stderr
        result = installation.script("restore-check", saved["file"], check=False, **env)
        assert result.returncode != 0 and "otra llave" in result.stderr
    finally:
        subprocess.run(["security", "delete-keychain", keychain], check=False)


def test_restore_needs_confirmation_and_a_file(installation, saved):
    assert installation.script("restore", check=False).returncode != 0
    result = installation.script("restore", saved["file"], stdin="sí\n", check=False)
    assert result.returncode != 0 and "Sin cambios" in result.stdout
    assert len(installation.files()) == 1


def test_restore_recovers_everything_after_backing_up_the_current_state(installation, saved):
    client = saved["client"]
    expires = {"name": "Claude", "expires_at": "2027-06-01T00:00:00Z"}
    token = ok(client.post("/api-tokens", json=expires))["token"]
    record(client, saved["account"], "DEPOSIT", "2026-01-08", currency="MXN", amount="777")
    changed = state(client)
    assert changed != saved["before"]
    # Se pierde el archivo de la evidencia
    installation.compose("exec", "-T", "app", "sh", "-c", "rm -r /srv/evidence/*")

    installation.script("restore", saved["file"], stdin="RESTAURAR\n")
    assert client.get("/accounts").status_code == 401
    assert httpx.get(f"{ORIGIN}/api/v1/accounts", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    client = installation.login(saved["email"])
    assert state(client) == saved["before"]
    # La base restaurada conserva permisos y sigue aceptando capturas
    record(client, saved["account"], "DEPOSIT", "2026-01-08", currency="MXN", amount="1")

    # El estado previo también se puede recuperar
    [_, previous] = installation.files()
    installation.script("restore", previous, stdin="RESTAURAR\n")
    recovered = state(installation.login(saved["email"]))
    del recovered["evidence"], changed["evidence"]
    assert recovered == changed


def test_restored_permissions_match_a_new_database(installation, saved):
    """Compara la estructura completa, con dueños, políticas y permisos, contra la de una base recién migrada."""
    def schema(database):
        dump = installation.compose("exec", "-T", "database", "pg_dump", "-U", "postgres", "--schema-only", database)
        return [line for line in dump.stdout.splitlines() if not line.startswith(("\\restrict", "\\unrestrict"))]

    sql = ("CREATE DATABASE nueva OWNER migrator", "REVOKE ALL ON DATABASE nueva FROM PUBLIC")
    for statement in sql:
        installation.compose("exec", "-T", "database", "psql", "-U", "postgres", "-c", statement)
    setup = (ROOT / "scripts/db-init.sh").read_text().split("\\connect inversiones\n")[1].split("SQL\n")[0]
    installation.compose("exec", "-T", "database", "psql", "-U", "postgres", "-d", "nueva", "-v", "ON_ERROR_STOP=1",
                         stdin=setup)
    installation.compose("run", "--rm", "-T", "-e", "DB_NAME=nueva", "migrate")
    assert schema("inversiones") == schema("nueva")
