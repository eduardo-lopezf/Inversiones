"""Rechaza cuerpos demasiado grandes antes de leerlos."""

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import Problem

DEFAULT = 256 * 1024
# El archivo de 10 MB más las cabeceras del formulario
UPLOAD = 10 * 1024 * 1024 + 64 * 1024


class BodyLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            limit = UPLOAD if scope["path"] == "/api/v1/evidence" else DEFAULT
            problem = None
            if b"transfer-encoding" in headers:
                problem = Problem(411, "length_required", "La solicitud debe indicar su tamaño")
            elif int(headers.get(b"content-length", b"0")) > limit:
                problem = Problem(413, "file_too_large", "El contenido supera el tamaño máximo")
            if problem:
                return await problem.response()(scope, receive, send)
        await self.app(scope, receive, send)
