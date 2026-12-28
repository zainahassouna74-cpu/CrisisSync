"""Runs migrations on the database named in DATABASE_URL. Never runs automatically at app startup."""
from alembic import context

from backend.database import Base, engine
from backend import models  # noqa: F401  (registers the tables)

with engine.connect() as connection:
    # One transaction for the whole upgrade: if any step fails, nothing changes.
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
