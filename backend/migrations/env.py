import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from mts_guardian.db.models import Base

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)
URL = os.environ["DATABASE_URL"]


def run_offline() -> None:
    context.configure(url=URL, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    with create_engine(URL).connect() as conn:
        context.configure(connection=conn, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run_offline() if context.is_offline_mode() else run_online()
