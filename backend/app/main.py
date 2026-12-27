"""Ensambla la API y sirve el dashboard compilado desde el mismo origen."""

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.audit.routes import router as audit_router
from app.catalog.routes import router as catalog_router
from app.core import errors, logging
from app.core.config import settings
from app.core.database import anonymous_tx
from app.core.limits import BodyLimit
from app.evidence.routes import router as evidence_router
from app.fixed_income.routes import router as fixed_income_router
from app.identity.routes import router as identity_router
from app.identity.tokens import TokenGate, presented
from app.ledger.routes import router as ledger_router
from app.market_data.routes import router as market_data_router
from app.portfolio.routes import router as portfolio_router
from app.reconciliation.routes import router as reconciliation_router
from app.trading.routes import router as trading_router

CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
]


class OriginGuard:
    """Rechaza escrituras que no nacen en nuestra página y agrega encabezados de protección."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def protected(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], *HEADERS]
                if scope["path"].startswith("/api/"):
                    message["headers"].append((b"cache-control", b"no-store"))
            await send(message)

        origin = dict(scope["headers"]).get(b"origin", b"").decode("latin-1")
        # Un navegador no agrega el token por su cuenta, así que ahí no hay origen que comprobar
        trusted = origin in settings().allowed_origins or presented(scope)
        if scope["method"] not in ("GET", "HEAD", "OPTIONS") and not trusted:
            response = errors.Problem(403, "invalid_origin", "Solicitud de un origen no permitido").response()
            return await response(scope, receive, protected)
        await self.app(scope, receive, protected)


def create_app() -> FastAPI:
    logging.configure()
    app = FastAPI(title="Plataforma de Inversiones API", docs_url=None, redoc_url=None, openapi_url=None)
    errors.install(app)
    # El último agregado es el primero en ejecutarse
    app.add_middleware(BodyLimit)
    app.add_middleware(TokenGate)
    app.add_middleware(OriginGuard)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.add_middleware(logging.AccessLog)

    api = APIRouter(prefix="/api/v1")
    for router in (
        identity_router, audit_router, catalog_router, ledger_router, portfolio_router, evidence_router,
        reconciliation_router, market_data_router, fixed_income_router, trading_router,
    ):
        api.include_router(router)
    app.include_router(api)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        with anonymous_tx() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ok"}

    if static := settings().static_dir:
        app.mount("/assets", StaticFiles(directory=static / "assets"))

        @app.get("/{path:path}")
        def dashboard(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise errors.not_found("esta dirección")
            return FileResponse(static / "index.html")

    return app


app = create_app()
