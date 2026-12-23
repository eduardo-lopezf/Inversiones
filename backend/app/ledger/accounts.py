import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.audit import service as audit
from app.catalog.models import Institution
from app.core.errors import Problem, invalid
from app.identity.context import Context
from app.ledger.models import Account
from app.ledger.schemas import AccountInput, AccountOut


def lock(db: Session, account_id: uuid.UUID) -> None:
    """Todo lo que escribe en una cuenta, o la concilia, ocurre de uno en uno."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(account_id), 0))))


def present(account: Account, status: str) -> AccountOut:
    return AccountOut(
        id=account.id, institution_code=account.institution.code, alias=account.alias,
        masked_number=f"••••{account.last4}" if account.last4 else None,
        reconciliation_status=status,
    )


def every(db: Session) -> list[Account]:
    query = select(Account).options(joinedload(Account.institution)).order_by(func.lower(Account.alias))
    return list(db.scalars(query))


def create(ctx: Context, data: AccountInput) -> AccountOut:
    try:
        with ctx.tx() as db:
            institution = db.scalar(select(Institution).where(Institution.code == data.institution_code))
            if institution is None:
                raise invalid({"institution_code": "Institución no disponible"})
            account = Account(
                id=uuid.uuid4(), workspace_id=ctx.workspace_id, institution=institution,
                alias=data.alias, last4=data.last4, status="active",
            )
            db.add(account)
            db.flush()
            audit.record(db, ctx, "account.create", account.id)
            return present(account, "never")
    except IntegrityError as error:
        raise Problem(409, "account_exists", "Ya tienes una cuenta con ese nombre") from error
