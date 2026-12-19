import pytest

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from app.core.database import (
    create_session_factory,
    get_database_session,
    initialize_database,
    shutdown_database,
)


@pytest.fixture
def test_engine(tmp_path):
    database_path = tmp_path / "acsip_test.db"

    database_url = URL.create(
        drivername="sqlite",
        database=str(database_path),
    )

    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False},
    )

    yield engine

    engine.dispose()


@pytest.fixture
def initialized_database(test_engine):
    initialize_database(test_engine)

    try:
        yield test_engine
    finally:
        shutdown_database()


def test_session_factory_creates_session(test_engine):
    session_factory = create_session_factory(test_engine)

    session = session_factory()

    try:
        assert isinstance(session, Session)
    finally:
        session.close()


def test_session_executes_sqlite_query(test_engine):
    session_factory = create_session_factory(test_engine)

    session = session_factory()

    try:
        result = session.execute(
            text("SELECT 1")
        ).scalar()

        assert result == 1
    finally:
        session.close()


def test_session_transaction_cleanup(test_engine):
    session_factory = create_session_factory(test_engine)

    session = session_factory()

    session.execute(text("SELECT 1"))

    assert session.in_transaction()

    session.close()

    assert not session.in_transaction()


def test_database_dependency_yields_session(
    initialized_database,
):
    dependency = get_database_session()
    session = next(dependency)

    assert isinstance(session, Session)

    dependency.close()


def test_database_dependency_closes_transaction(
    initialized_database,
):
    dependency = get_database_session()
    session = next(dependency)

    session.execute(text("SELECT 1"))

    assert session.in_transaction()

    dependency.close()

    assert not session.in_transaction()