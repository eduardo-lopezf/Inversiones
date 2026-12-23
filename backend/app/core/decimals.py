"""Decimales exactos: viajan como texto y nunca pasan por punto flotante (research.md R7)."""

import re
from decimal import ROUND_HALF_UP, Context, Decimal
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, PlainSerializer, WithJsonSchema

PATTERN = r"^-?[0-9]{1,18}(\.[0-9]{1,10})?$"
STORED = Decimal("1e-10")
CENT = Decimal("0.01")
# Precisión de sobra para que los pasos intermedios no pierdan dígitos
CONTEXT = Context(prec=60, rounding=ROUND_HALF_UP)


def parse(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if not isinstance(value, str) or not re.fullmatch(PATTERN, value, re.ASCII):
        raise ValueError("Debe ser un número escrito como texto, con hasta 10 decimales")
    return Decimal(value)


def store(value: Decimal) -> Decimal:
    """Redondea a la escala de NUMERIC(28,10)."""
    return value.quantize(STORED, context=CONTEXT)


def to_cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, context=CONTEXT)


def round_display(value: Decimal, places: int = 2) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), context=CONTEXT)


def to_text(value: Decimal) -> str:
    text = format(store(value), "f").rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _only_cents(value: Decimal) -> Decimal:
    if value != to_cents(value):
        raise ValueError("El efectivo admite como máximo 2 decimales")
    return value


Dec = Annotated[
    Decimal,
    BeforeValidator(parse),
    PlainSerializer(to_text, return_type=str),
    WithJsonSchema({"type": "string", "pattern": PATTERN}),
]
# Importe en efectivo: los bancos mueven centavos
Amount = Annotated[Dec, AfterValidator(_only_cents)]
