"""Construye movimientos en memoria con el mismo camino que la API: captura → partidas."""

import itertools
import uuid
from datetime import date

from app.ledger.legs import build_entry
from app.ledger.schemas import TransactionInput

ACCOUNT = uuid.UUID(int=1)
SIC = uuid.UUID(int=10)
US = uuid.UUID(int=20)
CONTRACT = uuid.UUID(int=30)
CURRENCIES = {SIC: "MXN", US: "USD"}
_sequence = itertools.count(1)
FX = {"fx_date": "2026-01-02", "fx_source": "prueba"}


def entry(type_: str, day: str | date, account: uuid.UUID = ACCOUNT, **fields):
    if fields.get("listing_id") == US and "fx_to_base" in fields:
        fields = {**FX, **fields}
    data = TransactionInput.model_validate({"account_id": account, "type": type_, "trade_date": day, **fields})
    built = build_entry(data, CURRENCIES.get(data.listing_id))
    return built.stored(uuid.uuid4(), next(_sequence))


def opening(day="2026-01-01", quantity="10", cost="1000", **more):
    return entry("OPENING", day, **{"listing_id": SIC, "quantity": quantity, "opening_cost": cost, **more})


def buy(day, quantity, price, **more):
    return entry("BUY", day, **{"listing_id": SIC, "quantity": quantity, "unit_price": price, **more})


def sell(day, quantity, price, **more):
    return entry("SELL", day, **{"listing_id": SIC, "quantity": quantity, "unit_price": price, **more})


def split(day, from_, to, listing=SIC):
    return entry("SPLIT", day, listing_id=listing, split_from=from_, split_to=to)


def contract_entry(type_, day, **fields):
    data = TransactionInput.model_validate(
        {"account_id": ACCOUNT, "type": type_, "trade_date": day, "contract_id": CONTRACT, **fields})
    return build_entry(data, "MXN").stored(uuid.uuid4(), next(_sequence))
