"""Respaldo cifrado y restauración (research.md R14). Lo ejecutan los scripts en un contenedor, nunca la API.

El archivo es un tar cifrado con age que contiene manifest.json, database.dump y las evidencias. El manifiesto guarda
la huella de cada tabla, tomada en la misma instantánea que el volcado, para comprobar que lo restaurado es idéntico.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql

from app.core.config import secret, settings

FORMAT = 1
KEY = "/run/secrets/backup_key"
STAGING = "inversiones_restaurada"
PREVIOUS = "inversiones_anterior"
EVIDENCE = re.compile(r"evidence/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/[0-9a-f]{64}")


class BackupError(Exception):
    """Explicación para quien ejecuta el script."""


def connect(role: str, password: str, database: str, **options) -> psycopg.Connection:
    s = settings()
    return psycopg.connect(
        host=s.db_host, port=s.db_port, user=role, password=secret(password), dbname=database, **options
    )


def run_postgres(tool: str, role: str, password: str, *arguments: str) -> None:
    s = settings()
    command = [tool, "-h", s.db_host, "-p", str(s.db_port), "-U", role, "--no-password", *arguments]
    subprocess.run(command, env={**os.environ, "PGPASSWORD": secret(password)}, check=True)  # noqa: S603


def fingerprints(db: psycopg.Connection) -> dict[str, list]:
    """Filas y huella de cada tabla, sin depender del orden físico ni de la configuración regional."""
    db.execute("SET LOCAL timezone = 'UTC'")
    db.execute("SET LOCAL datestyle = 'ISO'")
    tables = db.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").fetchall()
    query = sql.SQL("""SELECT count(*), encode(sha256(convert_to(
        coalesce(string_agg(t::text, chr(10) ORDER BY t::text COLLATE "C"), ''), 'UTF8')), 'hex') FROM {} t""")
    return {table: list(db.execute(query.format(sql.Identifier(table))).fetchone()) for (table,) in tables}


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def create(output) -> None:
    derived = subprocess.run(["age-keygen", "-y", KEY], capture_output=True, text=True, check=True)  # noqa: S603, S607
    evidence_dir = settings().evidence_dir
    with tempfile.TemporaryDirectory() as folder, connect("backup", "db_backup", settings().db_name) as db:
        db.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        db.read_only = True
        [snapshot] = db.execute("SELECT pg_export_snapshot()").fetchone()
        dump = Path(folder) / "database.dump"
        run_postgres("pg_dump", "backup", "db_backup", "--format=custom", f"--snapshot={snapshot}", f"--file={dump}",
                     settings().db_name)
        tables = fingerprints(db)
        evidence = [f"{w}/{h}" for w, h in db.execute("SELECT workspace_id, sha256 FROM evidence ORDER BY 1, 2")]

        # Las evidencias nunca se modifican ni se borran, así que pueden leerse después de la instantánea
        present = [e for e in evidence if (evidence_dir / e).is_file()]
        manifest = json.dumps({
            "format": FORMAT, "created_at": datetime.now(UTC).isoformat(timespec="seconds"), "tables": tables,
            "dump_sha256": sha256(dump), "evidence": present,
        }).encode()
        age = subprocess.Popen(["age", "-r", derived.stdout.strip()], stdin=subprocess.PIPE, stdout=output)  # noqa: S603, S607
        with age.stdin, tarfile.open(fileobj=age.stdin, mode="w|") as tar:
            header = tarfile.TarInfo("manifest.json")
            header.size = len(manifest)
            tar.addfile(header, io.BytesIO(manifest))
            tar.add(dump, "database.dump")
            for name in present:
                tar.add(evidence_dir / name, f"evidence/{name}")
        if age.wait():
            raise BackupError("No se pudo cifrar el respaldo")
    if missing := len(evidence) - len(present):
        print(f"Aviso: {missing} evidencia(s) ya no tenían su archivo", file=sys.stderr)


def _extract(source, root: Path) -> dict[str, str]:
    """Descifra en `root` y devuelve la huella de cada archivo. Solo admite los nombres que crea un respaldo."""
    hashes: dict[str, str] = {}
    age = subprocess.Popen(  # noqa: S603
        ["age", "-d", "-i", KEY], stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL  # noqa: S607
    )
    try:
        with tarfile.open(fileobj=age.stdout, mode="r|") as tar:
            for member in tar:
                expected = member.name in ("manifest.json", "database.dump") or EVIDENCE.fullmatch(member.name)
                if not member.isfile() or not expected or member.name in hashes:
                    raise BackupError("El respaldo contiene archivos inesperados")
                target = root / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("wb") as file:
                    shutil.copyfileobj(tar.extractfile(member), file)
                hashes[member.name] = sha256(target)
        # Lo que sigue al tar también debe autenticarse
        while age.stdout.read(65536):
            pass
        valid = age.wait() == 0
    except tarfile.TarError, EOFError:
        valid = False
    finally:
        age.kill()
        age.stdout.close()
        age.wait()
    if not valid:
        raise BackupError("El respaldo está dañado, incompleto o se cifró con otra llave")
    return hashes


@contextmanager
def opened(source, folder: Path | None = None) -> Iterator[tuple[Path, dict]]:
    """Descifra y comprueba el archivo completo antes de entregar algo."""
    with tempfile.TemporaryDirectory(dir=folder, prefix=".restauracion-") as name:
        root = Path(name)
        hashes = _extract(source, root)
        if not {"manifest.json", "database.dump"} <= hashes.keys():
            raise BackupError("El respaldo está incompleto")
        manifest = json.loads((root / "manifest.json").read_text())
        if manifest["format"] != FORMAT:
            raise BackupError("El respaldo se creó con otra versión de la aplicación")
        expected = {f"evidence/{e}": e.rsplit("/", 1)[1] for e in manifest["evidence"]}
        expected["database.dump"] = manifest["dump_sha256"]
        del hashes["manifest.json"]
        if hashes != expected:
            raise BackupError("El contenido del respaldo no coincide con su manifiesto")
        yield root, manifest


def summary(manifest: dict) -> str:
    rows = {table: count for table, (count, _) in manifest["tables"].items()}
    return (f"Respaldo del {manifest['created_at']}: {rows['account']} cuenta(s), {rows['transaction']} movimiento(s), "
            # Un respaldo anterior a la renta fija no tiene esa tabla
            f"{rows.get('contract', 0)} contrato(s) y {len(manifest['evidence'])} evidencia(s)")


def _stop_trading(db: psycopg.Connection) -> None:
    """Una aprobación, un teléfono perdido o un código de recuperación ya usado no deben revivir (003, R12)."""
    db.execute("""INSERT INTO trading_control (id, workspace_id, kind)
        SELECT gen_random_uuid(), id, 'PAUSE' FROM workspace""")
    db.execute("UPDATE second_factor SET status = 'replaced' WHERE status <> 'replaced'")
    db.execute("""INSERT INTO audit_event (id, workspace_id, actor_type, action, outcome)
        SELECT gen_random_uuid(), w.id, 'system', a, 'ok'
        FROM workspace w, unnest(ARRAY['trading.pause', 'second_factor.reset']) a""")


def restore(source) -> None:
    """Restaura en una base aparte y la compara con el manifiesto. No toca la que está en uso."""
    evidence_dir = settings().evidence_dir
    with opened(source, evidence_dir) as (root, manifest):
        name = sql.Identifier(STAGING)
        with connect("postgres", "db_superuser", "postgres", autocommit=True) as server:
            server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
            server.execute(sql.SQL("CREATE DATABASE {} OWNER migrator").format(name))
            # Lo demás viene en el volcado; esto es de la base y repite scripts/db-init.sh
            server.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(name))
            server.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO app, backup").format(name))
        run_postgres("pg_restore", "postgres", "db_superuser", "--exit-on-error", "--single-transaction",
                     f"--dbname={STAGING}", str(root / "database.dump"))
        with connect("postgres", "db_superuser", STAGING) as db:
            if fingerprints(db) != manifest["tables"]:
                raise BackupError("La base restaurada no coincide con el respaldo")
            # Un acceso revocado después del respaldo no debe revivir
            for table in ("session", "api_token"):
                query = sql.SQL("UPDATE {} SET revoked_at = now() WHERE revoked_at IS NULL")
                if table in manifest["tables"]:
                    db.execute(query.format(sql.Identifier(table)))
            # Uno anterior a las órdenes no tiene nada que detener
            if "trading_control" in manifest["tables"]:
                _stop_trading(db)
        for item in manifest["evidence"]:
            target = evidence_dir / item
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.replace(root / "evidence" / item, target)
        print(f"{summary(manifest)}. Idéntico al original")


def swap() -> None:
    """Pone en uso la base ya restaurada. La anterior queda en el respaldo previo."""
    in_use = settings().db_name
    current, staging, previous = (sql.Identifier(n) for n in (in_use, STAGING, PREVIOUS))
    rename = sql.SQL("ALTER DATABASE {} RENAME TO {}")
    with connect("postgres", "db_superuser", "postgres", autocommit=True) as server:
        server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(previous))
        server.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = ANY(%s)",
                       [[in_use, STAGING]])
        server.execute(rename.format(current, previous))
        try:
            server.execute(rename.format(staging, current))
        except psycopg.Error:
            server.execute(rename.format(previous, current))
            raise
        server.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(previous))


def inspect(source) -> None:
    with opened(source) as (_, manifest):
        print(summary(manifest))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["create", "inspect", "restore", "swap"])
    command = parser.parse_args().command
    try:
        match command:
            case "create":
                create(sys.stdout.buffer)
            case "inspect":
                inspect(sys.stdin.buffer)
            case "restore":
                restore(sys.stdin.buffer)
            case "swap":
                swap()
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        # Sin los argumentos: solo qué herramienta falló
        print(f"Falló {error.cmd[0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
