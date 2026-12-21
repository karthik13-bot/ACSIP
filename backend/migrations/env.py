from logging.config import fileConfig

from alembic import context

from app.core.database import create_database_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Database models will be registered here as ACSIP modules are developed.
target_metadata = None


def run_migrations_offline() -> None:
    """Generate migration SQL using the validated ACSIP database URL."""

    database_engine = create_database_engine()

    try:
        context.configure(
            url=database_engine.url,
            target_metadata=target_metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    finally:
        database_engine.dispose()


def run_migrations_online() -> None:
    """Run migrations against the selected ACSIP environment."""

    database_engine = create_database_engine()

    try:
        with database_engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        database_engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
