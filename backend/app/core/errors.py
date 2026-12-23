"""Errores application/problem+json, explicados y sin repetir lo que envió el cliente."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

log = logging.getLogger("app.error")


class Problem(Exception):
    def __init__(
        self, status: int, code: str, title: str, detail: str | None = None, fields: dict[str, str] | None = None
    ):
        super().__init__(code)
        self.status, self.code, self.title, self.detail, self.fields = status, code, title, detail, fields

    def response(self) -> JSONResponse:
        body = {
            "title": self.title, "status": self.status, "code": self.code,
            "detail": self.detail, "fields": self.fields,
        }
        return JSONResponse(
            {k: v for k, v in body.items() if v is not None}, self.status, media_type="application/problem+json"
        )


def invalid(fields: dict[str, str]) -> Problem:
    return Problem(422, "invalid_data", "Revisa los datos marcados", fields=fields)


def not_found(what: str) -> Problem:
    return Problem(404, "not_found", f"No se encontró {what}")


def _message(error: dict) -> str:
    match error["type"]:
        case "missing":
            return "Dato obligatorio"
        case "extra_forbidden":
            return "Dato no reconocido"
        case "value_error":
            return str(error["ctx"]["error"])
        case "string_too_long":
            return f"Máximo {error['ctx']['max_length']} caracteres"
        case "string_too_short":
            return f"Mínimo {error['ctx']['min_length']} caracteres"
    return "Valor no válido"


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def problem(_: Request, exc: Problem) -> JSONResponse:
        return exc.response()

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = {".".join(str(p) for p in e["loc"][1:]) or "body": _message(e) for e in exc.errors()}
        return invalid(fields).response()

    @app.exception_handler(HTTPException)
    async def http(_: Request, exc: HTTPException) -> JSONResponse:
        titles = {404: ("not_found", "No existe esta dirección"), 405: ("method_not_allowed", "Método no permitido")}
        code, title = titles.get(exc.status_code, ("http_error", "No se pudo atender la solicitud"))
        return Problem(exc.status_code, code, title).response()

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unexpected", exc_info=exc)
        return Problem(500, "internal_error", "Ocurrió un error inesperado").response()
