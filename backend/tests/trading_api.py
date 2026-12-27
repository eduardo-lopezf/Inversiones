"""Atajos para órdenes a través de la API, con el caso de quickstart.md de 003."""

import base64
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.core.database import workspace_tx
from app.identity import second_factor, totp
from tests.conftest import PASSWORD
from tests.ledger_api import API, confirm, create_account, create_listing, draft, record
from tests.market_api import portfolio, price, rate


class Clock:
    """Cada código sirve una vez: en lugar de esperar 30 segundos, avanza el reloj que los comprueba."""

    offset = 0

    def __call__(self) -> float:
        return time.time() + self.offset


clock = second_factor.clock = Clock()


def today() -> date:
    return datetime.now(UTC).astimezone(ZoneInfo("America/Mexico_City")).date()


def day(offset=0) -> str:
    return (today() + timedelta(offset)).isoformat()


class Phone:
    """La aplicación de autenticación."""

    password = PASSWORD

    def __init__(self, ws, activate=True):
        self.ws, self.key, self.recovery_codes = ws, None, []
        if activate:
            self.activate()

    def start(self, password=None, **proof):
        response = self.ws.client.post(f"{API}/second-factor", json={"password": password or self.password, **proof})
        if response.status_code == 201:
            secret = response.json()["secret"]
            self.pending = base64.b32decode(secret + "=" * (-len(secret) % 8))
        return response

    def confirm(self, code=None):
        response = self.ws.client.post(f"{API}/second-factor/confirm", json={"code": code or self.code(self.pending)})
        if response.status_code == 200:
            self.key, self.recovery_codes = self.pending, response.json()["recovery_codes"]
        return response

    def activate(self):
        started = self.start(**({"code": self.code()} if self.key else {}))
        assert started.status_code == 201, started.text
        confirmed = self.confirm()
        assert confirmed.status_code == 200, confirmed.text

    def code(self, key=None) -> str:
        """Un código que nadie ha usado."""
        clock.offset += 2 * totp.PERIOD
        return totp.code_at(key or self.key, totp.step_at(clock()))

    def wrong(self) -> str:
        now = totp.step_at(clock())
        valid = {totp.code_at(self.key, s) for s in range(now - 3, now + 4)}
        return next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555", "666666", "777777")
                    if c not in valid)


def post(ws, path, **body):
    return ws.client.post(f"{API}{path}", json=body)


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def code_of(response) -> str:
    return response.json()["code"]


class Case:
    """Cuenta con 10,000.00 en efectivo, 100 títulos de A y 200 de B, comisión, límites y código activo."""

    def __init__(self, ws, limits=True, real=True):
        self.ws = ws
        self.account = create_account(ws)
        self.a, self.b = create_listing(ws, "AAA"), create_listing(ws, "BBB")
        record(ws, self.account, "OPENING", "2026-01-02", currency="MXN", amount="10000")
        record(ws, self.account, "OPENING", "2026-01-02", listing_id=self.a, quantity="100", opening_cost="45000")
        record(ws, self.account, "OPENING", "2026-01-02", listing_id=self.b, quantity="200", opening_cost="40000")
        ok(price(ws, self.a, day(), "500"), 201)
        ok(price(ws, self.b, day(), "250"), 201)
        self.phone = Phone(ws)
        ok(post(ws, "/trading-fees", account_id=self.account, commission_rate="0.0025", vat_rate="0.16"))
        if limits:
            ok(self.limits())
        if real:
            enable_real(ws)

    def limits(self, order="10000", month="15000", age=1, listings=None, code=True):
        body = {"max_order_mxn": order, "max_month_mxn": month, "max_price_age_days": age,
                "listing_ids": listings or [self.a, self.b]}
        if code:
            body["code"] = self.phone.code() if code is True else code
        return self.ws.client.post(f"{API}/trading-limits", json=body)

    def settings(self):
        return ok(self.ws.client.get(f"{API}/trading-settings"))

    def control(self, kind, **body):
        return post(self.ws, "/trading-control", kind=kind, **body)

    def terms(self, listing, side, quantity, limit_price, **more):
        return {"account_id": self.account, "listing_id": listing, "side": side, "quantity": quantity,
                "limit_price": limit_price} | more

    def prepare(self, listing=None, side="BUY", quantity="19", limit_price="500", **more):
        body = {"request_id": uuid.uuid4().hex, "mode": "real"}
        return self.ws.client.post(
            f"{API}/orders", json=body | self.terms(listing or self.a, side, quantity, limit_price) | more
        )

    def buy(self, quantity="19", **more):
        return ok(self.prepare(quantity=quantity, **more), 201)

    def sell(self, quantity="40", **more):
        return ok(self.prepare(self.b, "SELL", quantity, "250", **more), 201)

    def rules(self, **changes):
        body = {"account_id": self.account, "currency": "MXN", "tolerance": "5", "allow_sells": True,
                "contribution_amount": "10000", "contribution_days": [],
                "targets": [{"listing_id": self.a, "weight": "60"}, {"listing_id": self.b, "weight": "40"}]}
        return ok(post(self.ws, "/investment-rules", **body | changes))

    def preview(self, kind="CONTRIBUTION", mode="real", **more):
        params = {"account_id": self.account, "kind": kind, "mode": mode, **more}
        return self.ws.client.get(f"{API}/order-proposal", params=params)

    def propose(self, kind="CONTRIBUTION", mode="real", **more):
        body = {"request_id": uuid.uuid4().hex, "account_id": self.account, "kind": kind, "mode": mode}
        return post(self.ws, "/order-proposals", **body | more)

    def get(self, order):
        return ok(self.ws.client.get(f"{API}/orders/{order['id']}"))

    def act(self, order, action, **body):
        return post(self.ws, f"/orders/{order['id']}/{action}", **body)

    def try_approve(self, order, code=None):
        return self.act(order, "approve", terms_id=order["terms_id"], code=code or self.phone.code())

    def approve(self, order):
        return ok(self.try_approve(order))

    def capture(self, order):
        return ok(self.act(order, "capture", terms_id=order["terms_id"]))

    def placed(self, **more):
        """Aprobada y capturada."""
        return self.capture(self.approve(self.buy(**more)))

    def fill_draft(self, order, quantity, unit_price, fee, vat, on=None, **more):
        fields = {"listing_id": order["listing_id"], "quantity": quantity, "unit_price": unit_price, "fee": fee,
                  "vat": vat, "order_id": order["id"], **more}
        return draft(self.ws, self.account, order["side"], on or day(), **fields)

    def fill(self, *args, **more):
        created = ok(self.fill_draft(*args, **more), 201)
        return ok(confirm(self.ws, created["id"], accept_duplicates=True))

    def practice(self, listing, side, quantity, limit_price):
        """Una orden de práctica completa."""
        order = ok(self.prepare(listing, side, quantity, limit_price, mode="practice"), 201)
        self.capture(self.approve(order))
        return ok(self.act(order, "practice-fills", quantity=quantity, price=limit_price))

    def quantity(self, listing):
        found = [p for p in portfolio(self.ws)["positions"] if p["listing_id"] == listing]
        return found[0]["quantity"] if found else "0"

    def cash(self):
        return portfolio(self.ws)["cash"][0]["total"]


def enable_real(ws):
    """Sin recorrer la práctica, que tiene sus propias pruebas."""
    with workspace_tx(ws.id) as db:
        db.execute(text("INSERT INTO trading_control (id, workspace_id, kind) VALUES (:id, :ws, 'ENABLE_REAL')"),
                   {"id": uuid.uuid4(), "ws": ws.id})


def shift(superuser, sql, **params):
    """Cambia algo que la aplicación no puede, como la hora de un registro."""
    with superuser.begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))
        connection.execute(text(sql), params)


def usd_listing(ws, ticker="USD"):
    listing = create_listing(ws, ticker, "US", "USD")
    ok(rate(ws, day(), "18"), 201)
    ok(price(ws, listing, day(), "50"), 201)
    return listing
