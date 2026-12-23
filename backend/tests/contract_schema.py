"""Valida respuestas contra contracts/api.yaml."""

from functools import lru_cache
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

CONTRACT = Path(__file__).parents[2] / "specs/001-portafolio-etf-banamex/contracts/api.yaml"


@lru_cache
def contract() -> dict:
    return yaml.safe_load(CONTRACT.read_text())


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
