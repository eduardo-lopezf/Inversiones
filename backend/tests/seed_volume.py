"""Crea 5,000 movimientos ficticios, con 100 contratos y 500 órdenes, para un usuario existente.

Uso: python -m tests.seed_volume correo

Usa las mismas reglas de captura y el mismo rol que la API. En los ETF no recalcula el efecto de cada movimiento.
"""

import dataclasses
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select, text

from app.catalog.models import Institution, Instrument, Listing
from app.core.database import anonymous_tx
from app.fixed_income import contracts
from app.fixed_income.schemas import ContractInput
from app.identity.context import Context
from app.identity.models import SecondFactor
from app.ledger import drafts
from app.ledger.drafts import _insert
from app.ledger.legs import build_entry
from app.ledger.models import Account
from app.ledger.schemas import TransactionInput
from app.market_data.models import FxRate, Price
from app.trading.models import (
    InvestmentRules,
    InvestmentTarget,
    OrderApproval,
    OrderEvent,
    OrderTerms,
    PracticeFill,
    TradeOrder,
    TradingControl,
    TradingFees,
    TradingLimits,
    TradingLimitsListing,
)

TOTAL = 5000
# De cada producto. Un PRLV pagado son 2 movimientos y un CEDE con doce pagos, 13
CONTRACTS = 50
FIXED_INCOME = 2 + CONTRACTS * (2 + 13)
PER_ACCOUNT = (TOTAL - FIXED_INCOME) // 2
START = date(2016, 1, 4)
ORDERS = 500


def movements(account, listings):
    """Dos depósitos y después ciclos de tres compras, un dividendo y una venta por ETF."""
    for currency in ("MXN", "USD"):
        yield {"type": "DEPOSIT", "currency": currency, "amount": Decimal(50_000_000)}, None
    for n in range(PER_ACCOUNT - 2):
        listing = listings[(n // 5) % len(listings)]
        kind = ("BUY", "BUY", "BUY", "DIVIDEND", "SELL")[n % 5]
        fields = {"type": kind, "listing_id": listing.id, "trade_date": START + timedelta(days=n)}
        if kind == "DIVIDEND":
            fields |= {"currency": listing.currency, "amount": Decimal(20), "withholding": Decimal(2)}
        else:
            fields |= {"quantity": Decimal(3 if kind == "BUY" else 4), "unit_price": Decimal(100 + n % 37),
                       "fee": Decimal("1.50"), "vat": Decimal("0.24")}
            if listing.currency == "USD":
                fields |= {"fx_to_base": Decimal(18), "fx_date": fields["trade_date"], "fx_source": "Prueba"}
        yield fields, listing


def add_contracts(ctx: Context, account: uuid.UUID) -> int:
    for amount in (4_000_000, 5_000_000):
        data = TransactionInput(account_id=account, type="DEPOSIT", trade_date=date(2025, 1, 2), currency="MXN",
                                amount=Decimal(amount))
        drafts.confirm(ctx, drafts.create(ctx, data).id, False)
    # Días 1 a 25: existen en todos los meses
    for n in range(CONTRACTS):
        day, principal = n % 25 + 1, str(10_000 + 100 * n)
        paid = {"interest": "100", "withholding": "9"}
        months = [date(2025 + (m // 12), m % 12 + 1, day) for m in range(1, 25)]
        plans = (
            ("PRLV", months[:1], [{"type": "REDEMPTION", "trade_date": months[0], "scheduled_date": months[0],
                                   "principal": principal, **paid}]),
            # Con pagos vencidos sin registrar: el caso con más avisos
            ("CEDE", months, [{"type": "INTEREST", "trade_date": d, "scheduled_date": d, **paid} for d in months[:12]]),
        )
        for product, dates, payments in plans:
            data = ContractInput.model_validate({
                "account_id": account, "product": product, "alias": f"{product} {n:02}", "currency": "MXN",
                "principal": principal, "payments": payments,
                "terms": {"annual_rate": "0.09", "start_date": date(2025, 1, day), "payment_dates": dates},
            })
            contracts.confirm(ctx, contracts.create(ctx, data).id, False)
    return FIXED_INCOME


def add_orders(ctx: Context, account: uuid.UUID, listings: list[tuple[uuid.UUID, uuid.UUID]]) -> None:
    """Reglas, límites y órdenes reales y de práctica en todos los estados que puede haber sin ejecuciones reales."""
    own = {"workspace_id": ctx.workspace_id}
    by = own | {"recorded_by": ctx.user_id}
    rate, vat, today = Decimal("0.0025"), Decimal("0.16"), date.today()
    with ctx.tx() as db:
        factor = SecondFactor(id=uuid.uuid4(), user_id=ctx.user_id, nonce=bytes(32), key_id="prueba", status="replaced",
                              last_step=0, failures=0, **own)
        db.add_all([
            factor, TradingControl(kind="ENABLE_REAL", **by),
            TradingFees(account_id=account, commission_rate=rate, vat_rate=vat, **by),
            TradingLimits(
                max_order_mxn=Decimal(100_000), max_month_mxn=Decimal(10_000_000), max_price_age_days=7, **by,
                listings=[TradingLimitsListing(listing_id=i, **own) for i, _ in listings],
            ),
            InvestmentRules(
                account_id=account, currency="MXN", tolerance=Decimal(5), allow_sells=True, **by,
                contribution_amount=Decimal(50_000), contribution_days=[],
                targets=[InvestmentTarget(listing_id=i, instrument_id=e, weight=Decimal(10), **own)
                         for i, e in listings],
            ),
        ])
        orders = [TradeOrder(id=uuid.uuid4(), mode="practice" if n % 2 else "real", actor_type="user",
                             actor_id=ctx.user_id, rationale="Prueba", **own) for n in range(ORDERS)]
        db.add_all(orders)
        db.flush()
        terms = [
            OrderTerms(
                id=uuid.uuid4(), order_id=o.id, account_id=account, listing_id=listings[n % len(listings)][0],
                side="BUY", quantity=Decimal(2), limit_price=Decimal(130), currency="MXN", commission_rate=rate,
                vat_rate=vat, valid_until=today + timedelta(days=5), recorded_by_type="user", **by,
            )
            for n, o in enumerate(orders)
        ]
        db.add_all(terms)
        db.flush()
        for n, (o, t) in enumerate(zip(orders, terms, strict=True)):
            # Por pares, real y práctica: aprobada, capturada, terminada y por aprobar
            stage = n // 2 % 4
            if stage < 3:
                db.add(OrderApproval(order_id=o.id, terms_id=t.id, approved_by=ctx.user_id, second_factor_id=factor.id,
                                     totp_step=n, **own))
            if stage in (1, 2):
                db.add(OrderEvent(order_id=o.id, kind="CAPTURED", **by))
            if stage == 2 and o.mode == "real":
                db.add(OrderEvent(order_id=o.id, kind="CLOSED", outcome="rejected", **by))
            elif stage == 2:
                db.add(PracticeFill(order_id=o.id, quantity=t.quantity, price=t.limit_price, fee=Decimal("0.65"),
                                    vat=Decimal("0.10"), trade_date=today, **by))


def seed(email: str) -> int:
    with anonymous_tx() as db:
        user = db.execute(text("SELECT * FROM find_login(:e)"), {"e": email}).mappings().one()
    ctx, count = Context(user["user_id"], user["workspace_id"]), 0
    with ctx.tx() as db:
        institution = db.scalars(select(Institution).where(Institution.code == "BANAMEX")).one()
        accounts = [Account(id=uuid.uuid4(), workspace_id=ctx.workspace_id, institution_id=institution.id, alias=a)
                    for a in ("Bolsa", "Retiro")]
        instruments = [Instrument(id=uuid.uuid4(), workspace_id=ctx.workspace_id, name=f"ETF {n}") for n in range(10)]
        db.add_all([*accounts, *instruments])
        db.flush()
        listings = [
            Listing(id=uuid.uuid4(), workspace_id=ctx.workspace_id, instrument_id=i.id, market=m, ticker=f"V{n}",
                    currency=c)
            for n, i in enumerate(instruments) for m, c in (("SIC", "MXN"), ("US", "USD"))
        ]
        db.add_all(listings)
        db.flush()
        yesterday = date.today() - timedelta(days=1)
        db.add_all(
            Price(workspace_id=ctx.workspace_id, listing_id=item.id, price_date=yesterday, value=Decimal(130),
                  currency=item.currency, source="Prueba", kind="manual")
            for item in listings
        )
        db.add(FxRate(workspace_id=ctx.workspace_id, rate_date=yesterday, rate=Decimal("17.5"), source="Prueba"))
        for account in accounts:
            for fields, listing in movements(account, listings):
                data = TransactionInput(account_id=account.id, **{"trade_date": START, **fields})
                entry = build_entry(data, listing.currency if listing else None)
                _insert(db, ctx, dataclasses.replace(entry, id=uuid.uuid4()), None)
                count += 1
        fixed_income = Account(
            id=uuid.uuid4(), workspace_id=ctx.workspace_id, alias="Plazo",
            institution_id=db.scalars(select(Institution.id).where(Institution.code == "BIM")).one(),
        )
        db.add(fixed_income)
        fixed_income_id = fixed_income.id
        operated = [(x.id, x.instrument_id) for x in listings if x.currency == "MXN"]
        first_account = accounts[0].id
    count += add_contracts(ctx, fixed_income_id)
    add_orders(ctx, first_account, operated)
    with ctx.tx() as db:
        found = db.execute(text("SELECT (SELECT count(*) FROM transaction), (SELECT count(*) FROM contract)")).one()
        orders = db.execute(text("SELECT count(*) FROM trade_order")).scalar()
    if orders != ORDERS:
        raise SystemExit(f"Se esperaban {ORDERS} órdenes: {orders}")
    if (count, *found) != (TOTAL, TOTAL, 2 * CONTRACTS):
        raise SystemExit(f"Se esperaban {TOTAL} movimientos y {2 * CONTRACTS} contratos: {count}, {found}")
    return count


if __name__ == "__main__":
    print(f"{seed(sys.argv[1])} movimientos")
