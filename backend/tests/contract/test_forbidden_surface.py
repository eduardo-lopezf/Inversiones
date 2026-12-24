"""Esta entrega no puede operar ni pedir accesos bancarios (constitución, IV y V; FR-021 y FR-022)."""

import re

from fastapi.openapi.utils import get_openapi

from app.main import app
from tests.contract_schema import contract

ORDERS = re.compile(r"order|orden|trade|trading|execut|approv|submit|broker", re.I)
BANKING = re.compile(
    r"passw|contrase|\bnip\b|\bpin\b|otp|netkey|cvv|secret|credential|clabe|card|username|client_number", re.I
)
# Datos permitidos: la fecha de operación y el acceso a esta misma aplicación
ALLOWED = {"trade_date", "LoginInput.password"}


def surface():
    return get_openapi(title="x", version="1", routes=app.routes)


def names():
    """Cada campo de entrada o salida y cada parámetro."""
    schema = surface()
    for model, definition in schema["components"]["schemas"].items():
        for name in definition.get("properties", {}):
            yield name, f"{model}.{name}"
    for operations in schema["paths"].values():
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                yield parameter["name"], parameter["name"]


def test_there_are_no_order_routes():
    paths = list(surface()["paths"])
    assert len(paths) > 15
    assert [p for p in paths if ORDERS.search(p)] == []


def test_no_field_is_for_orders_or_bank_credentials():
    found = [full for name, full in names() if ORDERS.search(name) or BANKING.search(name)]
    assert [f for f in found if f not in ALLOWED and f.split(".")[-1] not in ALLOWED] == []
    assert "LoginInput.password" in found


def test_every_route_is_in_the_contract():
    prefix = "/api/v1"
    built = {(p.removeprefix(prefix), m) for p, operations in surface()["paths"].items() for m in operations
             if p.startswith(prefix)}
    declared = {(p, m) for p, operations in contract()["paths"].items() for m in operations
                if m != "parameters"}
    assert built == declared
