"""Cliente del tipo de cambio FIX de Banxico, serie SF43718 (research.md R11).

https://www.banxico.org.mx/SieAPIRest/service/v1/
"""

import http.client
import json
import logging
import re
from datetime import date, datetime
from decimal import Decimal

from app.core.config import optional_secret
from app.core.decimals import parse as parse_decimal
from app.core.errors import Problem

HOST = "www.banxico.org.mx"
SERIES = "SF43718"
SOURCE = "Banxico FIX"
MAX_BYTES = 5 * 1024 * 1024
log = logging.getLogger("app.banxico")


def request(path: str, token: str) -> tuple[int, bytes]:
    """Sin seguir redirecciones: el token solo se envía a Banxico."""
    connection = http.client.HTTPSConnection(HOST, timeout=10)
    try:
        connection.request("GET", path, headers={"Bmx-Token": token, "Accept": "application/json"})
        response = connection.getresponse()
        return response.status, response.read(MAX_BYTES)
    finally:
        connection.close()


def _unavailable(detail: str) -> Problem:
    return Problem(502, "banxico_unavailable", "No se pudo obtener el tipo de cambio de Banxico", detail)


def parse(status: int, body: bytes) -> list[tuple[date, Decimal]]:
    if status in (400, 401, 403):
        raise _unavailable("Banxico rechazó la consulta. Comprueba que tu token siga vigente.")
    if status != 200:
        raise _unavailable("Banxico no está disponible. Inténtalo más tarde o captura el valor a mano.")
    try:
        [series] = json.loads(body)["bmx"]["series"]
        rates = []
        for item in series.get("datos", []):
            # N/E: no hubo publicación ese día
            if item["dato"] == "N/E":
                continue
            value = parse_decimal(re.sub(r",(?=\d{3})", "", item["dato"]))
            if value <= 0:
                raise ValueError("tipo de cambio no positivo")
            rates.append((datetime.strptime(item["fecha"], "%d/%m/%Y").date(), value))
        return rates
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise _unavailable("Banxico respondió con un formato inesperado. No se guardó ningún dato.") from error


def fetch(start: date, end: date) -> list[tuple[date, Decimal]]:
    token = optional_secret("banxico_token")
    if not token:
        raise Problem(
            409, "banxico_token_missing", "Falta el token de Banxico",
            "Captura el tipo de cambio a mano o agrega tu token con ./scripts/banxico-token.sh",
        )
    try:
        status, body = request(f"/SieAPIRest/service/v1/series/{SERIES}/datos/{start}/{end}", token)
    except (OSError, http.client.HTTPException) as error:
        log.warning("banxico %s", type(error).__name__)
        raise _unavailable("No hubo respuesta. Comprueba tu conexión a internet.") from None
    return parse(status, body)
