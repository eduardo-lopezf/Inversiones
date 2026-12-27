"""Respaldo y restauración con los scripts reales, en un proyecto de Compose y un Keychain desechables (SC-008)."""

import base64
import os
import secrets
import shutil
import subprocess
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.identity import totp
from tests.contracts_api import cede, prlv

ROOT = Path(__file__).parents[3]
PROJECT = "inversiones-test-backup"
PORT = 8423
ORIGIN = f"http://127.0.0.1:{PORT}"
PASSWORD = "una frase ficticia larga"
PNG = b"\x89PNG\r\n\x1a\n" + b"evidencia ficticia"
SECRETS = ("db-superuser", "db-app", "db-migrator", "db-backup", "master-key")
TRADING_PATHS = ("/orders", "/trading-settings")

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


def add_contract(client, body):
    draft = ok(client.post("/contract-drafts", json=body))
    return ok(client.post(f"/contract-drafts/{draft['id']}/confirm", json={}))


def record(client, account, type_, day, **fields):
    body = {"account_id": account, "type": type_, "trade_date": day, **fields}
    draft = ok(client.post("/transaction-drafts", json=body))
    return ok(client.post(f"/transaction-drafts/{draft['id']}/confirm", json={}))


class Phone:
    """La aplicación de autenticación, con el reloj real: cada activación permite tres códigos sin esperar."""

    def __init__(self, client, **proof):
        self.client, self.offset = client, -2
        started = ok(client.post("/second-factor", json={"password": PASSWORD, **proof}))
        self.secret = started["secret"]
        self.key = base64.b32decode(self.secret + "=" * (-len(self.secret) % 8))
        confirmed = ok(client.post("/second-factor/confirm", json={"code": self.code()}))
        self.recovery_codes = confirmed["recovery_codes"]

    def code(self) -> str:
        self.offset += 1
        return totp.code_at(self.key, totp.step_at(time.time()) + self.offset)


def add_trading(client, account, listing) -> dict:
    """Límites, comisión, reglas y una orden aprobada. El teléfono se cambió con un código de recuperación."""
    lost = Phone(client)
    used = lost.recovery_codes[0]
    phone = Phone(client, recovery_code=used)
    today = datetime.now(UTC).astimezone(ZoneInfo("America/Mexico_City")).date().isoformat()
    ok(client.post("/prices", json={"listing_id": listing, "price_date": today, "value": "130", "source": "Bancanet"}))
    ok(client.post("/trading-limits", json={"max_order_mxn": "5000", "max_month_mxn": "9000", "max_price_age_days": 7,
                                            "listing_ids": [listing], "code": phone.code()}))
    ok(client.post("/trading-fees", json={"account_id": account, "commission_rate": "0.0025", "vat_rate": "0.16"}))
    ok(client.post("/investment-rules", json={
        "account_id": account, "currency": "MXN", "tolerance": "5", "allow_sells": False, "contribution_amount": "1000",
        "contribution_days": [], "targets": [{"listing_id": listing, "weight": "100"}]}))
    prepared = ok(client.post("/order-proposals", json={
        "request_id": "respaldo-1", "account_id": account, "kind": "CONTRIBUTION", "mode": "practice"}))
    [order] = prepared["orders"]
    approval = {"terms_id": order["terms_id"], "code": phone.code()}
    assert ok(client.post(f"/orders/{order['id']}/approve", json=approval))["status"] == "approved"
    return {"lost": lost, "phone": phone, "used": used, "order": order["id"]}


def trading_state(client) -> dict:
    return {path: ok(client.get(path)) for path in TRADING_PATHS}


def state(client) -> dict:
    """Lo que el usuario ve: cifras, movimientos, contratos, conciliaciones y el contenido de cada evidencia."""
    paths = ("/portfolio?as_of=2026-01-09", "/transactions", "/accounts", "/instruments", "/reconciliations",
             "/income?from=2026-01-01&to=2026-01-31", "/portfolio?as_of=2026-04-30", "/contracts?as_of=2026-04-30",
             "/payment-calendar?from=2026-01-01&to=2027-12-31", "/interest?from=2026-01-01&to=2026-12-31",
             "/tax-certificates", "/withholding-rates")
    seen = {path: ok(client.get(path)) for path in paths}
    ids = {e for t in seen["/transactions"]["items"] for e in t["evidence_ids"]}
    ids |= {c["evidence_id"] for c in seen["/tax-certificates"]}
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
    """Una cuenta de cada institución con todo lo que se puede capturar, ya respaldadas."""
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
    bim = ok(client.post("/accounts", json={"institution_code": "BIM", "alias": "Plazo"}))["id"]
    record(client, bim, "DEPOSIT", "2026-01-15", currency="MXN", amount="250000")
    add_contract(client, prlv(bim))
    contract = add_contract(client, cede(bim, terms={"annual_rate": "0.08"}))
    # Dos versiones de las condiciones
    terms = {"alias": "CEDE enero", "reason": "Error de captura", "terms": contract["terms"] | {"annual_rate": "0.09"}}
    draft = ok(client.post(f"/contracts/{contract['id']}/terms-drafts", json=terms))
    ok(client.post(f"/contract-drafts/{draft['id']}/confirm", json={}))
    pdf = b"%PDF-1.4 constancia ficticia"
    proof = ok(client.post("/evidence", files={"file": ("c.pdf", pdf, "application/pdf")}))["id"]
    ok(client.post("/tax-certificates", json={"account_id": bim, "year": 2026, "currency": "MXN", "evidence_id": proof,
                                              "nominal_interest": "5227.78", "withholding": "500"}))
    ok(client.post("/withholding-rates", json={"year": 2025, "rate": "0.005", "source": "Prueba"}))
    ok(client.post("/reconciliations", json={
        "account_id": bim, "as_of": "2026-04-30", "securities": [], "cash": [{"currency": "MXN", "total": "134737.09"}],
        "contracts": [{"contract_id": contract["id"], "principal": "120000"}]}))
    trading = add_trading(client, account, listing)
    before = state(client)
    assert before["evidence"] == {evidence: PNG, proof: pdf}
    assert before["/interest?from=2026-01-01&to=2026-12-31"]["total"]["withholding"] == "490.69"
    assert [c["terms"]["annual_rate"] for c in before["/contracts?as_of=2026-04-30"]] == ["0.1", "0.09"]
    result = installation.script("backup")
    [file] = installation.files()
    return {"client": client, "email": email, "account": account, "before": before, "file": file,
            "output": result.stdout, "trading": trading, "orders": trading_state(client)}


def test_the_backup_is_encrypted_private_and_warns_about_the_key(installation, saved):
    content = saved["file"].read_bytes()
    assert content.startswith(b"age-encryption.org/v1")
    # La evidencia completa: tres bytes sueltos como "PNG" aparecen por azar en un archivo cifrado
    assert b"nota privada" not in content and PNG not in content and b"evidencia ficticia" not in content
    assert saved["file"].stat().st_mode & 0o077 == 0
    assert "2 cuenta(s), 10 movimiento(s), 2 contrato(s) y 2 evidencia(s)" in saved["output"]
    assert "backup-key.sh" in saved["output"] and "AGE-SECRET" not in saved["output"]


def test_the_second_factor_key_is_not_in_the_database(installation, saved):
    """El respaldo es un volcado de la base: lo que no esté aquí, tampoco está en él."""
    dump = installation.compose("exec", "-T", "database", "pg_dump", "-U", "postgres", "--data-only", "inversiones")
    assert "second_factor" in dump.stdout
    for phone in (saved["trading"]["lost"], saved["trading"]["phone"]):
        for private in (phone.secret, phone.key.hex(), *phone.recovery_codes,
                        *(c.replace("-", "") for c in phone.recovery_codes)):
            assert private not in dump.stdout
    assert installation.env["INV_MASTER_KEY"] not in dump.stdout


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


def check_that_nothing_authorized_revives(client, saved):
    """SC-009: órdenes, límites y reglas idénticos, con paro y sin aprobaciones ni segundo factor vigentes."""
    trading, before, after = saved["trading"], saved["orders"], trading_state(client)
    assert after["/trading-settings"]["paused"] and not before["/trading-settings"]["paused"]
    for name in ("limits", "fees", "rules", "practice", "real_enabled"):
        assert after["/trading-settings"][name] == before["/trading-settings"][name]
    [order], [approved] = after["/orders"]["items"], before["/orders"]["items"]
    assert (approved["status"], order["status"]) == ("approved", "prepared")
    calculated = {"status", "approved_at", "can_capture", "issues", "passed_checks", "reserved_cash"}
    assert {k: v for k, v in order.items() if k not in calculated} == {
        k: v for k, v in approved.items() if k not in calculated}
    history = ok(client.get(f"/orders/{trading['order']}"))["history"]
    assert [h["kind"] for h in history] == ["PREPARED", "APPROVED"]

    resume = {"kind": "RESUME", "code": trading["phone"].code()}
    assert client.post("/trading-control", json=resume).json()["code"] == "second_factor_required"
    assert ok(client.get("/second-factor"))["active"] is False
    new = Phone(client)
    # Con uno activo se pide una prueba, y las anteriores ya no sirven
    for old in (trading["used"], trading["phone"].recovery_codes[1]):
        rejected = client.post("/second-factor", json={"password": PASSWORD, "recovery_code": old})
        assert (rejected.status_code, rejected.json()["code"]) == (422, "invalid_code")
    assert not ok(client.post("/trading-control", json={"kind": "RESUME", "code": new.code()}))["paused"]
    assert ok(client.get(f"/orders/{trading['order']}"))["status"] == "prepared"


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
    check_that_nothing_authorized_revives(client, saved)
    # La base restaurada conserva permisos y sigue aceptando capturas
    record(client, saved["account"], "DEPOSIT", "2026-01-08", currency="MXN", amount="1")

    # El estado previo también se puede recuperar
    [_, previous] = installation.files()
    installation.script("restore", previous, stdin="RESTAURAR\n")
    recovered = state(installation.login(saved["email"]))
    del recovered["evidence"], changed["evidence"]
    assert recovered == changed


def psql(installation, database, script):
    installation.compose("exec", "-T", "database", "psql", "-U", "postgres", "-d", database, "-v", "ON_ERROR_STOP=1",
                         stdin=script)


def new_database(installation, name, revision="head"):
    """Una base recién creada, como lo hace scripts/db-init.sh, hasta la versión indicada."""
    psql(installation, "postgres", f"CREATE DATABASE {name} OWNER migrator;"
                                   f"REVOKE ALL ON DATABASE {name} FROM PUBLIC;"
                                   f"GRANT CONNECT ON DATABASE {name} TO app, backup;")
    setup = (ROOT / "scripts/db-init.sh").read_text().split("\\connect inversiones\n")[1].split("SQL\n")[0]
    psql(installation, name, setup)
    installation.compose("run", "--rm", "-T", "-e", f"DB_NAME={name}", "migrate", "alembic", "upgrade", revision)


def schema(installation, database):
    dump = installation.compose("exec", "-T", "database", "pg_dump", "-U", "postgres", "--schema-only", database)
    return [line for line in dump.stdout.splitlines() if not line.startswith(("\\restrict", "\\unrestrict"))]


def test_restored_permissions_match_a_new_database(installation, saved):
    """Compara la estructura completa, con dueños, políticas y permisos, contra la de una base recién migrada."""
    new_database(installation, "nueva")
    assert schema(installation, "inversiones") == schema(installation, "nueva")


# Captura con la forma que tenía el libro antes de la migración 0006
OLD_LEDGER = """
CREATE TEMP TABLE x AS SELECT m.workspace_id w, m.user_id u, gen_random_uuid() a, gen_random_uuid() i,
    gen_random_uuid() l, gen_random_uuid() t FROM membership m;
INSERT INTO account (id, workspace_id, institution_id, alias)
    SELECT a, w, (SELECT id FROM institution WHERE code = 'BANAMEX'), 'Anterior' FROM x;
INSERT INTO instrument (id, workspace_id, name) SELECT i, w, 'ETF anterior' FROM x;
INSERT INTO listing (id, workspace_id, instrument_id, market, ticker, currency) SELECT l, w, i, 'SIC', 'ANT', 'MXN'
    FROM x;
INSERT INTO transaction (id, workspace_id, account_id, type, trade_date, settlement_date, source, recorded_by)
    SELECT t, w, a, 'OPENING', '2026-01-02', '2026-01-02', 'manual', u FROM x;
INSERT INTO transaction_leg (id, workspace_id, transaction_id, position, kind, category, listing_id, quantity,
                             cost_amount)
    SELECT gen_random_uuid(), w, t, 0, 'SECURITY', 'opening', l, 10, 1000 FROM x;
INSERT INTO transaction_leg (id, workspace_id, transaction_id, position, kind, category, currency, amount)
    SELECT gen_random_uuid(), w, t, 1, 'CASH', 'opening', 'MXN', 5000 FROM x;
"""


def test_a_backup_from_before_fixed_income_is_upgraded(installation, saved, tmp_path):
    """Va al final: deja en uso la base anterior."""
    new_database(installation, "vieja", "0005")
    email = f"{uuid.uuid4().hex}@example.test"
    installation.compose("run", "--rm", "-T", "-e", "DB_NAME=vieja", "migrate", "python", "-m", "app.identity.cli",
                         "create-user", "--email", email, stdin=PASSWORD + "\n")
    psql(installation, "vieja", OLD_LEDGER)
    file = tmp_path / "anterior.age"
    # Como scripts/backup.sh, pero sobre la otra base
    command = ('. scripts/lib.sh; load_backup_key; '
               'docker compose run --rm -T -e DB_NAME=vieja backup </dev/null >"$1"')
    installation.run("bash", "-euc", command, "scripts/backup.sh", str(file))

    result = installation.script("restore", file, stdin="RESTAURAR\n")
    assert "1 cuenta(s), 1 movimiento(s), 0 contrato(s) y 0 evidencia(s)" in result.stdout
    client = installation.login(email)
    portfolio = ok(client.get("/portfolio?as_of=2026-01-09"))
    [position], [cash] = portfolio["positions"], portfolio["cash"]
    assert (position["quantity"], position["cost"], cash["total"]) == ("10", "1000", "5000")
    assert schema(installation, "inversiones") == schema(installation, "nueva")
    # Es anterior a las órdenes: no hay nada que detener
    settings = ok(client.get("/trading-settings"))
    assert (settings["paused"], settings["limits"], settings["real_enabled"]) == (False, None, False)
    # Y ya acepta contratos
    bim = ok(client.post("/accounts", json={"institution_code": "BIM", "alias": "Plazo"}))["id"]
    record(client, bim, "DEPOSIT", "2026-01-15", currency="MXN", amount="250000")
    assert add_contract(client, prlv(bim))["status"] == "finished"
