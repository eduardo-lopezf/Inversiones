"""Herramientas de renta fija (contracts/mcp-tools.md de 002)."""

import asyncio
from datetime import date

import pytest
from mcp import Client

from investment_mcp.server import build
from tests.conftest import FakeApi, content

pytestmark = pytest.mark.usefixtures("token")
ID = "00000000-0000-0000-0000-000000000001"
PERIOD = {"date_from": "2026-01-01", "date_to": "2026-12-31"}
ACCOUNTS = [{"id": "a", "alias": "BIM", "reconciliation_status": "balanced"}]
ESTIMATE = {"gross": "900", "withholding": "88.77", "net": "811.23"}
OVERDUE = {"scheduled_date": "2026-05-15", "status": "overdue", "estimate": ESTIMATE, "paid": None}
PAID = {"scheduled_date": "2026-04-15", "status": "paid", "estimate": ESTIMATE, "paid": {"gross": "930"}}
CONTRACT = {"id": "c", "alias": "CEDE enero", "status": "active", "history_complete": True, "missing": [],
            "terms": {"annual_rate": "0.09", "interest_basis": 360, "withholding_basis": 365}, "schedule": [PAID]}
CALENDAR = {"from": "2026-01-01", "to": "2026-12-31", "missing": [], "overdue": [], "items": [PAID]}
INTEREST = {"from": "2026-01-01", "to": "2026-12-31", "items": [], "years": [], "total": {"gross": "5227.78"}}


def test_contracts_pass_filters_and_terms_untouched():
    api = FakeApi(contracts=[CONTRACT], accounts=ACCOUNTS)
    result = content(api.call("list_contracts", as_of="2026-04-30", account_id=ID, status="active"))
    assert result == {"data": [CONTRACT], "as_of": "2026-04-30", "warnings": []}
    assert dict(api.requests[0].url.params) == {"as_of": "2026-04-30", "account_id": ID, "status": "active"}


def test_contract_warnings_are_counts():
    contracts = [
        {**CONTRACT, "schedule": [PAID, OVERDUE, OVERDUE]}, {**CONTRACT, "history_complete": False},
        {**CONTRACT, "missing": ["2025", "2024"]}, {**CONTRACT, "missing": ["2025"]},
    ]
    accounts = [{**ACCOUNTS[0], "reconciliation_status": "differences"}]
    warnings = content(FakeApi(contracts=contracts, accounts=accounts).call("list_contracts"))["warnings"]
    assert len(warnings) == 4
    assert warnings[0].startswith("1 contrato(s)") and "vencidos sin registrar" in warnings[0]
    assert warnings[1].startswith("1 contrato(s)") and "historial incompleto" in warnings[1]
    assert "2024, 2025" in warnings[2]
    assert "la institución" in warnings[3] and "Bancanet" not in str(warnings)


def test_calendar_maps_the_period_and_warns_about_what_is_overdue():
    api = FakeApi(**{"payment-calendar": {**CALENDAR, "overdue": [OVERDUE, OVERDUE], "missing": ["2028"]}},
                  accounts=ACCOUNTS)
    result = content(api.call("get_payment_calendar", **PERIOD))
    assert dict(api.requests[0].url.params) == {"from": "2026-01-01", "to": "2026-12-31"}
    # Lo vencido se juzga a hoy, no al final del periodo
    assert result["as_of"] == str(date.today())
    assert len(result["data"]["overdue"]) == 2 and result["data"]["overdue"][0]["estimate"] == ESTIMATE
    assert result["warnings"][0].startswith("2 pago(s)") and "2028" in result["warnings"][1]


def test_interest_warns_when_the_record_may_be_incomplete():
    contracts = [{**CONTRACT, "history_complete": False, "missing": ["2025"], "schedule": [OVERDUE]}]
    api = FakeApi(interest=INTEREST, contracts=contracts, accounts=ACCOUNTS)
    result = content(api.call("get_interest", **PERIOD))
    assert (result["data"], result["as_of"]) == (INTEREST, "2026-12-31")
    # Son hechos registrados: la tasa para estimar no importa aquí
    assert len(result["warnings"]) == 2 and "tasa" not in str(result["warnings"])


def test_portfolio_warns_about_matured_contracts():
    data = {"as_of": "2026-05-01", "complete": True, "missing": [], "includes_cash": True, "positions": [], "fx": None,
            "contracts": [{"status": "overdue"}, {"status": "active"}], "reconciliation": []}
    [warning] = content(FakeApi(portfolio=data).call("get_portfolio"))["warnings"]
    assert warning.startswith("1 contrato(s)")


def test_transactions_by_contract():
    api = FakeApi(transactions={"items": [], "next_cursor": None}, accounts=ACCOUNTS)
    content(api.call("list_transactions", contract_id=ID, type="INTEREST"))
    assert dict(api.requests[0].url.params) == {"contract_id": ID, "type": "INTEREST", "limit": "50"}


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("list_contracts", {"status": "vigente"}), ("get_payment_calendar", {"date_from": "2026-01-01"}),
     ("get_interest", {"date_from": "ayer", "date_to": "2026-01-01"})],
)
def test_invalid_parameters_never_reach_the_api(tool, arguments):
    api = FakeApi()
    assert api.call(tool, **arguments).is_error and api.requests == []


def test_descriptions_tell_estimates_from_facts():
    async def tools():
        async with Client(build()) as session:
            return {t.name: t.description for t in (await session.list_tools()).tools}

    found = asyncio.run(tools())
    for name in ("list_contracts", "get_payment_calendar"):
        assert "estimate" in found[name] and "paid" in found[name]
    assert "Bancanet" not in str(found)
