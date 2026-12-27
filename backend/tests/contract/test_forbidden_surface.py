"""Nada puede enviar una orden a una institución ni pedir accesos bancarios (constitución, IV y V)."""

import re

from fastapi.openapi.utils import get_openapi

from app.main import app
from tests.contract_schema import contract

SENDING = re.compile(r"submit|send|execut|broker|place|transmit", re.I)
BANKING = re.compile(
    r"passw|contrase|\bnip\b|\bpin\b|otp|netkey|cvv|secret|credential|clabe|card|username|client_number", re.I
)
# El acceso a esta misma aplicación y su segundo factor
ALLOWED = {"LoginInput.password", "ActivationInput.password", "ActivationOut.secret"}
ORDER_PATHS = {
    "/orders", "/orders/{id}", "/orders/{id}/terms", "/orders/{id}/approve", "/orders/{id}/capture",
    "/orders/{id}/close", "/orders/{id}/practice-fills", "/order-proposal", "/order-proposals",
}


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


def test_no_route_sends_an_order():
    paths = {p.removeprefix("/api/v1") for p in surface()["paths"]}
    assert len(paths) > 30
    assert {p for p in paths if "/order" in p} == ORDER_PATHS
    assert [p for p in paths if SENDING.search(p)] == []


def test_no_field_is_for_bank_credentials():
    assert {full for name, full in names() if BANKING.search(name)} == ALLOWED


def test_every_route_is_in_the_contract():
    prefix = "/api/v1"
    built = {(p.removeprefix(prefix), m) for p, operations in surface()["paths"].items() for m in operations
             if p.startswith(prefix)}
    declared = {(p, m) for p, operations in contract()["paths"].items() for m in operations
                if m != "parameters"}
    assert built == declared
