"""Valida respuestas contra el contrato efectivo: el de 001 más los fragmentos de 002 y 003 (002/research.md R10)."""

from functools import lru_cache, reduce
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

SPECS = Path(__file__).parents[2] / "specs"
PARTS = ("001-portafolio-etf-banamex", "002-renta-fija-bim", "003-ordenes-etf")


def merge(base, extra, path=""):
    """Une objetos y concatena listas. Repetir un valor es un error: una entrega no redefine a otra."""
    if isinstance(base, dict) and isinstance(extra, dict):
        return base | {k: merge(base[k], v, f"{path}/{k}") if k in base else v for k, v in extra.items()}
    if isinstance(base, list) and isinstance(extra, list):
        if repeated := [x for x in extra if x in base]:
            raise ValueError(f"{path}: repetido {repeated}")
        return base + extra
    raise ValueError(f"{path}: definido dos veces")


@lru_cache
def contract() -> dict:
    return reduce(merge, (yaml.safe_load((SPECS / part / "contracts/api.yaml").read_text()) for part in PARTS))


def assert_matches(response, method: str, path: str, status: int):
    """Comprueba el código y, si el contrato define un esquema, el cuerpo."""
    assert response.status_code == status, response.text
    spec = contract()
    documented = spec["paths"][path][method]["responses"][str(status)]
    if "$ref" in documented:
        documented = spec["components"]["responses"][documented["$ref"].rsplit("/", 1)[1]]
    for media_type, content in documented.get("content", {}).items():
        assert response.headers["content-type"].startswith(media_type)
        if "json" in media_type:
            schema = {**content["schema"], "components": spec["components"]}
            Draft202012Validator(schema).validate(response.json())
    return response
