from collections.abc import Generator
from pathlib import Path
from threading import RLock

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session, sessionmaker

from app.core.environment import load_environment


# Runtime database objects
engine: Engine | None = None
SessionLocal: sessionmaker[Session] | None = None

# Track whether ACSIP created and owns the engine.
_owns_engine = False

# Protect initialization and shutdown operations.
_database_lock = RLock()


def create_database_engine() -> Engine:
    """
    Create a SQLAlchemy engine using validated ACSIP configuration.
    """

    environment, database_path = load_environment()

    database_path = Path(database_path)

    database_url = URL.create(
        drivername="sqlite",
        database=str(database_path),
    )

    return create_engine(
        database_url,
        connect_args={"check_same_thread": False},
        echo=(environment == "test"),
    )


def create_session_factory(
    database_engine: Engine,
) -> sessionmaker[Session]:
    """
    Create a reusable session factory for the supplied engine.
    """

    return sessionmaker(
        bind=database_engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def initialize_database(
    database_engine: Engine | None = None,
) -> None:
    """
    Initialize the runtime database.

    An injected engine remains owned by its caller.
    """

    global engine, SessionLocal, _owns_engine

    with _database_lock:

        if engine is not None:
            raise RuntimeError("Database is already initialized.")

        owns_engine = database_engine is None
        selected_engine = database_engine

        try:
            if selected_engine is None:
                selected_engine = create_database_engine()

            session_factory = create_session_factory(
                selected_engine
            )

        except Exception:
            if owns_engine and selected_engine is not None:
                selected_engine.dispose()

            raise

        engine = selected_engine
        SessionLocal = session_factory
        _owns_engine = owns_engine


def get_database_session() -> Generator[Session, None, None]:
    """
    Provide a database session and close it after use.
    """

    with _database_lock:
        session_factory = SessionLocal

    if session_factory is None:
        raise RuntimeError(
            "Database is not initialized. "
            "Call initialize_database() first."
        )

    session = session_factory()

    try:
        yield session
    finally:
        session.close()


def shutdown_database() -> None:
    """
    Release the runtime database resources.

    Only dispose engines created and owned by ACSIP.
    """

    global engine, SessionLocal, _owns_engine

    with _database_lock:
        current_engine = engine
        should_dispose = _owns_engine

        engine = None
        SessionLocal = None
        _owns_engine = False

        if current_engine is not None and should_dispose:
            current_engine.dispose()