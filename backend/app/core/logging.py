"""Registros JSON. Nunca incluyen cuerpos, parámetros, cookies ni encabezados."""

import json
import logging
import time
import traceback

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            **getattr(record, "data", {}),
        }
        if record.exc_info and record.exc_info[1]:
            # Tipo y ubicación, sin el mensaje: podría contener datos del usuario
            error = record.exc_info[1]
            entry["error"] = type(error).__name__
            entry["where"] = [f"{f.filename}:{f.lineno}" for f in traceback.extract_tb(error.__traceback__)[-6:]]
        return json.dumps(entry, ensure_ascii=False)


def configure() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Starlette vuelve a lanzar los errores no controlados; ya quedaron en app.error sin datos
    logging.getLogger("uvicorn.error").addFilter(lambda r: not (r.exc_info and "ASGI" in r.getMessage()))


class AccessLog:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.log = logging.getLogger("app.access")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/healthz":
            return await self.app(scope, receive, send)
        start, status = time.perf_counter(), 500

        async def capture(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            route = scope.get("route")
            data = {
                "method": scope["method"],
                "route": getattr(route, "path", "otro"),
                "status": status,
                "ms": round((time.perf_counter() - start) * 1000),
            }
            self.log.info("request", extra={"data": data})
