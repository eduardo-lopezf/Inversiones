from alembic import context
from sqlalchemy import create_engine

from app.core.database import database_url

engine = create_engine(database_url("migrator"), hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
