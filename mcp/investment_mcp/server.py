"""Servidor MCP. Devuelve las cifras de la API sin recalcularlas y prepara órdenes (contracts/mcp-tools.md)."""

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from investment_mcp.client import Client
from investment_mcp.envelope import (
    UNTRUSTED,
    account_warnings,
    calendar_warnings,
    contract_warnings,
    envelope,
    order_warnings,
    portfolio_warnings,
    proposal_warnings,
    record_warnings,
    settings_warnings,
)

Market = Literal["SIC", "BMV", "US"]
TransactionType = Literal[
    "OPENING", "BUY", "SELL", "DIVIDEND", "FEE", "TAX", "DEPOSIT", "WITHDRAWAL", "FX_CONVERSION", "SPLIT", "REVERSAL",
    "PLACEMENT", "INTEREST", "REDEMPTION",
]
ContractStatus = Literal["active", "overdue", "finished"]
OrderMode = Literal["real", "practice"]
OrderStatus = Literal["prepared", "approved", "captured", "partial", "filled", "cancelled", "rejected", "expired"]
ProposalKind = Literal["CONTRIBUTION", "REBALANCE"]
# Los decimales viajan como texto, para no pasar por punto flotante
Figure = Annotated[str, Field(pattern=r"^[0-9]{1,18}(\.[0-9]{1,10})?$")]
RequestId = Annotated[str, Field(min_length=8, max_length=80)]
Rationale = Annotated[str, Field(min_length=1, max_length=500)]
INSTRUCTIONS = (
    "Consulta el portafolio de inversiones del usuario y, si este dio permiso, prepara órdenes de ETF. Nunca las aprueba, "
    "envía ni ejecuta: el usuario aprueba cada una en el dashboard con su código, que no debes pedir. Antes de preparar, "
    "confirma en la conversación los términos y si es real o de práctica. No elijas ETF, porcentajes ni montos que el "
    "usuario no haya definido. "
    "Usa las cifras tal como llegan, menciona su fecha (`as_of`) y comunica siempre `warnings`. " + UNTRUSTED
)


def build(transport: httpx.AsyncBaseTransport | None = None) -> MCPServer:
    server = MCPServer("investment-portfolio", instructions=INSTRUCTIONS, log_level="WARNING")
    api = Client(transport)

    def register(function, reads: bool):
        hints = ToolAnnotations(
            read_only_hint=reads, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        )
        description = f"{function.__doc__} {UNTRUSTED}"
        return server.tool(description=description, annotations=hints)(function)

    def tool(function):
        return register(function, True)

    def writing_tool(function):
        return register(function, False)

    async def statuses() -> list[str]:
        return account_warnings(a["reconciliation_status"] for a in await api.get("/accounts"))

    @tool
    async def get_portfolio(
        as_of: date | None = None, account_id: UUID | None = None, market: Market | None = None
    ) -> dict[str, Any]:
        """Posiciones, contratos de renta fija, efectivo, valor en MXN, costo, ganancias, efecto cambiario y exposición
        a una fecha. Sin as_of usa hoy. Con market, el total no incluye efectivo ni renta fija. accrued_interest es un
        estimado bruto que no forma parte del total."""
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
        contract_id: UUID | None = None,
        cursor: str | None = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """Movimientos, del más reciente al más antiguo. Si next_cursor no es nulo, hay más: pásalo en cursor.
        Un movimiento con reversed_by_id fue cancelado y no cuenta."""
        data = await api.get(
            "/transactions", account_id=account_id, instrument_id=instrument_id, listing_id=listing_id, market=market,
            type=type, contract_id=contract_id, cursor=cursor, limit=limit, **{"from": date_from, "to": date_to},
        )
        return envelope(data, str(date_to or date.today()), await statuses())

    @tool
    async def get_income(date_from: date, date_to: date) -> dict[str, Any]:
        """Dividendos brutos, retenciones y netos de un periodo, por ETF y moneda. No incluye los intereses de renta
        fija: para ellos usa get_interest."""
        data = await api.get("/income", **{"from": date_from, "to": date_to})
        return envelope(data, data["to"], await statuses())

    @tool
    async def get_reconciliation_status() -> dict[str, Any]:
        """Por cuenta, si el registro cuadra con lo que muestra su institución, y su conciliación más reciente con cada
        diferencia de títulos, efectivo o capital de contratos (institución menos registro)."""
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

    @tool
    async def list_contracts(
        as_of: date | None = None, account_id: UUID | None = None, status: ContractStatus | None = None
    ) -> dict[str, Any]:
        """Contratos PRLV y CEDE a una fecha, con capital vigente, condiciones (tasa anual como fracción, bases de días
        y fechas) y calendario. En cada fecha, estimate es un cálculo y paid es un pago registrado: presenta lo primero
        como estimado y menciona las condiciones usadas. accrued_interest también es un estimado, bruto y sin cobrar.
        status: active es vigente, overdue es vencido sin registrar su devolución y finished es terminado."""
        data = await api.get("/contracts", as_of=as_of, account_id=account_id, status=status)
        return envelope(data, str(as_of or date.today()), contract_warnings(data) + await statuses())

    @tool
    async def get_payment_calendar(date_from: date, date_to: date) -> dict[str, Any]:
        """Pagos programados de renta fija en un periodo. overdue trae siempre los vencidos sin registrar, aunque queden
        fuera del periodo. estimate es un cálculo y paid es un pago registrado: presenta lo primero como estimado.
        totals suma solo lo que falta cobrar, incluido lo vencido. Las condiciones usadas están en list_contracts."""
        data = await api.get("/payment-calendar", **{"from": date_from, "to": date_to})
        # Lo vencido se juzga a hoy, aunque el periodo sea otro
        return envelope(data, str(date.today()), calendar_warnings(data) + await statuses())

    @tool
    async def get_interest(date_from: date, date_to: date) -> dict[str, Any]:
        """Intereses de renta fija ya registrados, con retención de ISR y neto, por contrato y por año según la fecha
        real de pago. Son hechos, no estimados."""
        data = await api.get("/interest", **{"from": date_from, "to": date_to})
        contracts = await api.get("/contracts")
        return envelope(data, data["to"], record_warnings(contracts) + await statuses())

    @tool
    async def get_trading_settings() -> dict[str, Any]:
        """Límites de órdenes y lo que queda del mes, reales y de práctica, ETF permitidos, comisiones, reglas de
        inversión por cuenta, tasas de impuesto registradas, paro y aportaciones pendientes. Las tasas son fracciones
        y los porcentajes objetivo suman 100."""
        data = await api.get("/trading-settings")
        return envelope(data, str(date.today()), settings_warnings(data))

    @tool
    async def list_orders(
        mode: OrderMode | None = None, status: OrderStatus | None = None, account_id: UUID | None = None
    ) -> dict[str, Any]:
        """Órdenes de ETF, de la más reciente a la más antigua, reales y de práctica según mode, con costo, estado y lo
        ejecutado. prepared espera aprobación, approved está aprobada sin capturar y captured ya está en la
        institución. Una orden no es un movimiento: solo cuenta en el portafolio lo que se registró como ejecutado."""
        data = await api.get("/orders", mode=mode, status=status, account_id=account_id, limit=200)
        warnings = order_warnings(data["items"])
        if data["next_cursor"]:
            warnings.append("Solo se muestran las 200 órdenes más recientes: usa los filtros para ver otras.")
        return envelope(data, str(date.today()), warnings)

    @tool
    async def preview_order_proposal(
        account_id: UUID, kind: ProposalKind, mode: OrderMode, amount: Figure | None = None
    ) -> dict[str, Any]:
        """Calcula, sin guardar nada, qué órdenes acercan una cuenta a la distribución que definió el usuario.
        CONTRIBUTION compra con una aportación: amount, o la de las reglas si falta. REBALANCE vende lo que excede y no
        lleva amount. notes explica qué la redujo. Pregunta al usuario si es real o de práctica."""
        data = await api.get("/order-proposal", account_id=account_id, kind=kind, mode=mode, amount=amount)
        return envelope(data, data["as_of"], proposal_warnings(data))

    @writing_tool
    async def prepare_order(
        request_id: RequestId,
        mode: OrderMode,
        account_id: UUID,
        listing_id: UUID,
        side: Literal["BUY", "SELL"],
        quantity: Figure,
        limit_price: Figure,
        rationale: Rationale,
        valid_until: date | None = None,
    ) -> dict[str, Any]:
        """Prepara una orden de ETF con precio límite, que queda en espera. No la autoriza, envía ni ejecuta: di al usuario
        que debe revisarla y aprobarla en el dashboard. Confirma antes con él todos los términos y el modo. quantity es
        entera. Para reintentar usa el mismo request_id; para otra orden, uno nuevo. rationale es el motivo que verá."""
        data = await api.prepare(
            "/orders", request_id=request_id, mode=mode, account_id=account_id, listing_id=listing_id, side=side,
            quantity=quantity, limit_price=limit_price, valid_until=valid_until, rationale=rationale,
        )
        return envelope(data, str(date.today()), order_warnings([data]))

    @writing_tool
    async def prepare_order_proposal(
        request_id: RequestId,
        account_id: UUID,
        kind: ProposalKind,
        mode: OrderMode,
        rationale: Rationale,
        amount: Figure | None = None,
    ) -> dict[str, Any]:
        """Prepara todas las órdenes de una propuesta, o ninguna. Se calcula de nuevo al prepararla. No las autoriza, envía
        ni ejecuta: el usuario aprueba cada una por separado en el dashboard. Muéstrale antes preview_order_proposal y
        pide su confirmación. Para reintentar usa el mismo request_id."""
        data = await api.prepare(
            "/order-proposals", request_id=request_id, account_id=account_id, kind=kind, mode=mode, amount=amount,
            rationale=rationale,
        )
        return envelope(data, data["proposal"]["as_of"], order_warnings(data["orders"]))

    return server


if __name__ == "__main__":
    build().run("stdio")
