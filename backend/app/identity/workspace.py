from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.identity.models import Workspace


def today(db: Session) -> date:
    """La fecha de hoy en la zona horaria del espacio."""
    return datetime.now(ZoneInfo(db.scalars(select(Workspace.timezone)).one())).date()
