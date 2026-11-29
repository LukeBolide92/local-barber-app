from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from models import Client, Service, Collaborator, Appointment  # noqa: F401
from db.database import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _version_schema(dialect_name) -> str | None:
    # Per PostgreSQL usa lo schema dedicato "barber_app"; per SQLite usa quello predefinito.
    return "barber_app" if (dialect_name or "").lower() == "postgresql" else None


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    dialect_name = url.split("://", 1)[0] if url else None
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        transactional_ddl=False,
        version_table="alembic_version",
        version_table_schema=_version_schema(dialect_name),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table="alembic_version",
            version_table_schema=_version_schema(connection.dialect.name),
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
