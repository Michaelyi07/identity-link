"""Alembic environment — database URL from IDENTITY_LINK_DATABASE_URL (env-only)."""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from identity_link.db import Base
from identity_link import models  # noqa: F401  (register tables on Base.metadata)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    url = os.environ.get("IDENTITY_LINK_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "IDENTITY_LINK_DATABASE_URL is not set "
            "(example: postgresql+psycopg2://<user>:<password>@<db-host>:5432/identity_link)"
        )
    return url


def run_migrations_offline() -> None:
    context.configure(url=get_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(get_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
