"""Servidor MCP de solo lectura. Devuelve las cifras de la API sin recalcularlas (contracts/mcp-tools.md)."""

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from investment_mcp.client import Client
from investment_mcp.envelope import UNTRUSTED, account_warnings, envelope, portfolio_warnings

Market = Literal["SIC", "BMV", "US"]
TransactionType = Literal[
    "OPENING", "BUY", "SELL", "DIVIDEND", "FEE", "TAX", "DEPOSIT", "WITHDRAWAL", "FX_CONVERSION", "SPLIT", "REVERSAL"
]
INSTRUCTIONS = (
    "Consulta el portafolio de inversiones del usuario. Es de solo lectura: no puede registrar, corregir ni operar. "
    "Usa las cifras tal como llegan, menciona su fecha (`as_of`) y comunica siempre `warnings`. " + UNTRUSTED
)


def build(transport: httpx.AsyncBaseTransport | None = None) -> MCPServer:
    server = MCPServer("investment-portfolio", instructions=INSTRUCTIONS, log_level="WARNING")
    api = Client(transport)

    def tool(function):
        hints = ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        )
        description = f"{function.__doc__} {UNTRUSTED}"
        return server.tool(description=description, annotations=hints)(function)

    async def statuses() -> list[str]:
        return account_warnings(a["reconciliation_status"] for a in await api.get("/accounts"))

    @tool
    async def get_portfolio(
        as_of: date | None = None, account_id: UUID | None = None, market: Market | None = None
    ) -> dict[str, Any]:
        """Posiciones, efectivo, valor en MXN, costo, ganancias, efecto cambiario y exposición a una fecha.
        Sin as_of usa hoy. Con market, el total no incluye efectivo."""
        data = await api.get("/portfolio", as_of=as_of, account_id=account_id, market=market)
        return envelope(data, data["as_of"], portfolio_warnings(data))

    @tool
    async def list_accounts() -> dict[str, Any]:
        """Cuentas con su número enmascarado y su estado de conciliación."""
        data = await api.get("/accounts")
        warnings = account_warnings(a["reconciliation_status"] for a in data)
        return envelope(data, str(date.today()), warnings)

    @tool
    async def list_transactions(
        account_id: UUID | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        instrument_id: UUID | None = None,
        listing_id: UUID | None = None,
        market: Market | None = None,
        type: TransactionType | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """Movimientos, del más reciente al más antiguo. Si next_cursor no es nulo, hay más: pásalo en cursor.
        Un movimiento con reversed_by_id fue cancelado y no cuenta."""
        data = await api.get(
            "/transactions", account_id=account_id, instrument_id=instrument_id, listing_id=listing_id, market=market,
            type=type, cursor=cursor, limit=limit, **{"from": date_from, "to": date_to},
        )
        return envelope(data, str(date_to or date.today()), await statuses())

    @tool
    async def get_income(date_from: date, date_to: date) -> dict[str, Any]:
        """Dividendos brutos, retenciones y netos de un periodo, por ETF y moneda."""
        data = await api.get("/income", **{"from": date_from, "to": date_to})
        return envelope(data, data["to"], await statuses())

    @tool
    async def get_reconciliation_status() -> dict[str, Any]:
        """Por cuenta, si el registro cuadra con Bancanet, y su conciliación más reciente con cada diferencia
        (Bancanet menos registro)."""
        accounts = await api.get("/accounts")
        # La API las entrega de la más reciente a la más antigua
        latest: dict[str, Any] = {}
        for item in await api.get("/reconciliations"):
            latest.setdefault(item["account_id"], item)
        data = [
            {"account_id": a["id"], "alias": a["alias"], "status": a["reconciliation_status"],
             "latest": latest.get(a["id"])}
            for a in accounts
        ]
        return envelope(data, str(date.today()), account_warnings(a["status"] for a in data))

    @tool
    async def find_instrument(q: Annotated[str, Field(min_length=1, max_length=120)]) -> dict[str, Any]:
        """Busca ETF registrados por nombre, clave o ISIN y devuelve sus identificadores y mercados."""
        return envelope(await api.get("/instruments", q=q), str(date.today()))

    return server


if __name__ == "__main__":
    build().run("stdio")
