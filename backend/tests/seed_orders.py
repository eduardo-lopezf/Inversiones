"""Prepara el caso de quickstart.md de 003 para el recorrido: python -m tests.seed_orders correo

Escribe la clave del código de 6 dígitos, que solo existe en la instalación de pruebas. Los códigos que usa son de hace
20 minutos, para que el recorrido no tenga que esperar los siguientes.
"""

import base64
import os
import sys
from types import SimpleNamespace

from tests.conftest import new_client
from tests.ledger_api import API
from tests.trading_api import Case, Phone, clock


def main(email: str) -> str:
    clock.offset = -20 * 60
    Phone.password = os.environ["E2E_PASSWORD"]
    client = new_client()
    response = client.post(f"{API}/session", json={"email": email, "password": Phone.password})
    assert response.status_code < 300, response.text
    case = Case(SimpleNamespace(client=client), real=False)
    assert not case.settings()["real_enabled"]
    return base64.b32encode(case.phone.key).decode().rstrip("=")


if __name__ == "__main__":
    print(main(sys.argv[1]))
