"""Alembic-Umgebung: verbindet sich mit der PostgreSQL-Datenbank und führt die Migrationen aus."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from python import util

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Die Migrationen sind handgeschriebenes SQL, es gibt keine Modelle zum Vergleichen
target_metadata = None


def get_url() -> str:
    """Gleiche Zugangsdaten wie die App, aber mit dem psycopg-3-Treiber für SQLAlchemy."""
    return util.get_url().replace("postgresql://", "postgresql+psycopg://", 1)


def run_migrations_offline() -> None:
    """Gibt das SQL nur aus, ohne sich mit der Datenbank zu verbinden."""
    context.configure(url=get_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Verbindet sich mit der Datenbank und führt alle offenen Migrationen aus."""
    engine = create_engine(get_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
