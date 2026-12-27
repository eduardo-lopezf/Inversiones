"""Lo que solo se puede hacer desde esta Mac.

Uso: python -m app.identity.cli create-user --email correo  (la contraseña llega por la entrada estándar)
     Da de alta al usuario inicial con el rol de migraciones; la API no puede crear usuarios.
     python -m app.identity.cli reset-second-factor --email correo
     Anula el segundo factor y activa el paro. Corre en el contenedor de la aplicación, con su mismo rol.
"""

import argparse
import sys
import uuid

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import database_url, set_workspace
from app.identity import second_factor
from app.identity.models import Membership, User, Workspace
from app.identity.service import MIN_PASSWORD, hasher, normalize_email


def create_user(email: str, password: str) -> tuple[uuid.UUID, uuid.UUID]:
    email = normalize_email(email)
    if "@" not in email:
        raise ValueError("El correo no es válido")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres")

    user_id, workspace_id = uuid.uuid4(), uuid.uuid4()
    engine = create_engine(database_url("migrator"), hide_parameters=True)
    try:
        with Session(engine) as db, db.begin():
            if db.scalar(select(User.id).where(User.email == email)):
                raise ValueError("Ya existe un usuario con ese correo")
            # El dueño de las tablas también está sujeto a RLS
            set_workspace(db, workspace_id)
            db.add_all([
                User(id=user_id, email=email, password_hash=hasher.hash(password)),
                Workspace(id=workspace_id, name="Personal"),
            ])
            db.flush()
            db.add(Membership(user_id=user_id, workspace_id=workspace_id))
    finally:
        engine.dispose()
    return user_id, workspace_id


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-user").add_argument("--email", required=True)
    commands.add_parser("reset-second-factor").add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        if args.command == "reset-second-factor":
            second_factor.reset(args.email)
            print("Segundo factor anulado y paro activado")
            return 0
        create_user(args.email, sys.stdin.readline().rstrip("\r\n"))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print("Usuario creado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
