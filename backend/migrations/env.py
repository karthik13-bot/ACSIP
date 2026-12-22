import logging
from pathlib import Path
from logging.config import fileConfig

from alembic import context

from app.core.database import build_database_url, create_database_engine
from app.core.environment import load_environment
from app.core.model_registry import import_models
from app.core.sqlite_support import foreign_keys_suspended

config = context.config

if config.config_file_name is not None:
    # Keep loggers that already exist (the application's, and pytest's when
    # Alembic is run inside the test suite).
    fileConfig(config.config_file_name, disable_existing_loggers=False)

logger = logging.getLogger("alembic.env")

# Import every registered model module so the shared Base.metadata is
# complete before autogenerate compares it with the database.
# Registration lives in app/core/model_registry.py (MODEL_MODULES).
target_metadata = import_models()


def _announce_target() -> Path:
    """Log which environment and database file this run will touch.

    The database is always selected by load_environment() (ACSIP_ENV and
    ACSIP_DATABASE_PATH); there is no other way to choose one. An invalid or
    missing configuration raises here, before any connection is opened.
    Returns the validated database path.
    """

    environment, database_path = load_environment()

    logger.info(
        "ACSIP migration target: environment=%s database=%s",
        environment,
        database_path,
    )

    return database_path


def run_migrations_offline() -> None:
    """Generate migration SQL for the validated ACSIP database.

    No engine is created and nothing connects to the database: the URL is
    built directly from the path validated by load_environment().
    """

    database_url = build_database_url(_announce_target())

    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against the selected ACSIP environment."""

    _announce_target()

    database_engine = create_database_engine()

    try:
        with database_engine.connect() as connection:
            # SQLite batch migrations recreate tables, which is unsafe with
            # foreign keys enforced; they are suspended, verified with
            # PRAGMA foreign_key_check, and restored afterwards.
            with foreign_keys_suspended(connection):
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    compare_type=True,
                    render_as_batch=True,
                )

                with context.begin_transaction():
                    context.run_migrations()

    finally:
        database_engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
