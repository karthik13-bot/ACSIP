"""
SQLite connection policy and database engine lifecycle (P1.3).

All databases are temporary files created under ``tmp_path`` (outside the
project ``data/`` directory) using ACSIP_ENV=test.
"""

import asyncio
import logging
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core import database, sqlite_support
from app.core.database import (
    create_database_engine,
    get_database_session,
    initialize_database,
    shutdown_database,
)
from app.core.environment import EnvironmentConfigError, load_environment
from app.core.sqlite_support import (
    SQLITE_BUSY_TIMEOUT_MS,
    ForeignKeyViolationError,
    configure_sqlite_engine,
    foreign_keys_suspended,
)


@pytest.fixture
def test_database_file(tmp_path, monkeypatch) -> Path:
    database_file = tmp_path / "acsip_policy.db"

    monkeypatch.setenv("ACSIP_ENV", "test")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", str(database_file))

    return database_file


@pytest.fixture(autouse=True)
def clean_runtime_state():
    shutdown_database()

    yield

    shutdown_database()


@pytest.fixture
def engine(test_database_file):
    database_engine = create_database_engine()

    yield database_engine

    database_engine.dispose()


def pragma(connection, name):
    return connection.exec_driver_sql(f"PRAGMA {name}").scalar()


def statements_executed(database_engine) -> list[str]:
    """Record the SQL sent on every new connection, before the policy runs."""

    statements: list[str] = []

    event.listen(
        database_engine,
        "connect",
        lambda dbapi, _record: dbapi.set_trace_callback(statements.append),
        insert=True,
    )

    return statements


def count_disposals(database_engine) -> dict:
    counter = {"disposed": 0}

    event.listen(
        database_engine,
        "engine_disposed",
        lambda _engine: counter.__setitem__(
            "disposed", counter["disposed"] + 1
        ),
    )

    return counter


# --- Connection policy -----------------------------------------------------


def test_engine_targets_the_validated_environment_database(
    engine, test_database_file
):
    _environment, database_path = load_environment()

    assert Path(engine.url.database) == database_path
    assert database_path == test_database_file.resolve()


def test_every_connection_applies_the_policy(engine):
    with engine.connect() as first, engine.connect() as second:
        for connection in (first, second):
            assert pragma(connection, "foreign_keys") == 1
            assert pragma(connection, "journal_mode").lower() == "wal"
            assert pragma(connection, "busy_timeout") == SQLITE_BUSY_TIMEOUT_MS


def test_policy_applies_to_connections_opened_after_dispose(engine):
    with engine.connect() as connection:
        assert pragma(connection, "foreign_keys") == 1

    engine.dispose()

    with engine.connect() as connection:
        assert pragma(connection, "foreign_keys") == 1
        assert pragma(connection, "journal_mode").lower() == "wal"


def test_foreign_keys_are_enforced(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE parent (id INTEGER PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE child (id INTEGER PRIMARY KEY, "
            "parent_id INTEGER REFERENCES parent(id))"
        )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO child VALUES (1, 99)")


def test_busy_timeout_makes_a_second_writer_wait(
    test_database_file, monkeypatch
):
    monkeypatch.setattr(sqlite_support, "SQLITE_BUSY_TIMEOUT_MS", 300)

    database_engine = create_database_engine()

    try:
        with database_engine.connect() as holder, database_engine.connect() as waiter:
            holder.exec_driver_sql("BEGIN IMMEDIATE")

            started = time.monotonic()

            with pytest.raises(OperationalError, match="locked"):
                waiter.exec_driver_sql("BEGIN IMMEDIATE")

            elapsed = time.monotonic() - started

            holder.rollback()

        assert 0.2 <= elapsed < 5
    finally:
        database_engine.dispose()


def test_wal_side_files_are_removed_after_dispose(engine, test_database_file):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (id INTEGER)")
        connection.exec_driver_sql("INSERT INTO t VALUES (1)")

    engine.dispose()

    assert test_database_file.exists()
    assert not Path(f"{test_database_file}-wal").exists()
    assert not Path(f"{test_database_file}-shm").exists()


def test_warning_is_logged_when_wal_is_unavailable(caplog):
    # An in-memory SQLite database cannot use WAL, which stands in for a
    # file system that refuses it.
    memory_engine = configure_sqlite_engine(create_engine("sqlite://"))

    try:
        with caplog.at_level(logging.WARNING, logger="acsip.database"):
            with memory_engine.connect() as connection:
                assert pragma(connection, "foreign_keys") == 1

        assert "WAL mode could not be enabled" in caplog.text
    finally:
        memory_engine.dispose()


# --- WAL: first conversion and contention ---------------------------------


def test_new_database_is_converted_to_wal_once(engine):
    statements = statements_executed(engine)

    with engine.connect() as first, engine.connect() as second:
        assert pragma(first, "journal_mode").lower() == "wal"
        assert pragma(second, "journal_mode").lower() == "wal"

    assert statements.count("PRAGMA journal_mode=WAL") == 1


def test_a_database_already_in_wal_mode_is_not_converted_again(engine):
    with engine.connect():
        pass

    engine.dispose()

    statements = statements_executed(engine)

    with engine.connect() as connection:
        assert pragma(connection, "journal_mode").lower() == "wal"

    assert "PRAGMA journal_mode" in statements
    assert "PRAGMA journal_mode=WAL" not in statements


def test_a_failed_wal_conversion_does_not_break_the_connection(
    test_database_file, monkeypatch, caplog
):
    # An existing database in the default rollback-journal mode, with another
    # connection holding a write transaction: the first conversion to WAL
    # cannot happen now and fails immediately ("database is locked").
    seed = sqlite3.connect(test_database_file)
    seed.execute("CREATE TABLE t (x)")
    seed.commit()
    seed.close()

    monkeypatch.setattr(sqlite_support, "SQLITE_BUSY_TIMEOUT_MS", 0)

    holder = sqlite3.connect(test_database_file, timeout=0, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")

    database_engine = create_database_engine()

    try:
        with caplog.at_level(logging.WARNING, logger="acsip.database"):
            with database_engine.connect() as connection:
                assert pragma(connection, "foreign_keys") == 1
                assert pragma(connection, "journal_mode").lower() == "delete"

        assert "could not be enabled" in caplog.text
        assert "database is locked" in caplog.text

        # Once the lock is gone the next connection completes the conversion.
        holder.execute("ROLLBACK")
        database_engine.dispose()

        with database_engine.connect() as connection:
            assert pragma(connection, "journal_mode").lower() == "wal"
    finally:
        holder.close()
        database_engine.dispose()


def test_concurrent_first_connections_all_succeed(engine):
    workers = 12
    barrier = threading.Barrier(workers)
    errors: list[str] = []
    modes: list[str] = []

    def open_connection() -> None:
        try:
            with engine.connect() as connection:
                # Hold every connection open at the same time.
                barrier.wait(timeout=30)
                modes.append(pragma(connection, "journal_mode").lower())
        except Exception as exc:
            errors.append(repr(exc))

    threads = [threading.Thread(target=open_connection) for _ in range(workers)]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    assert errors == []
    assert modes == ["wal"] * workers


def test_missing_foreign_key_support_is_an_error():
    class FakeCursor:
        sql = ""

        def execute(self, sql):
            self.sql = sql
            return self

        def fetchone(self):
            return None if self.sql == "PRAGMA foreign_keys" else ("wal",)

        def close(self):
            pass

    class FakeConnection:
        def cursor(self):
            return FakeCursor()

    with pytest.raises(RuntimeError, match="could not be enabled"):
        sqlite_support.configure_sqlite_connection(FakeConnection(), None)


# --- configure_sqlite_engine ----------------------------------------------


def test_configure_sqlite_engine_is_idempotent(tmp_path):
    database_engine = create_engine(f"sqlite:///{tmp_path / 'idem.db'}")

    try:
        assert configure_sqlite_engine(database_engine) is database_engine
        configure_sqlite_engine(database_engine)
        configure_sqlite_engine(database_engine)

        statements = statements_executed(database_engine)

        with database_engine.connect() as connection:
            assert pragma(connection, "foreign_keys") == 1

        assert statements.count("PRAGMA foreign_keys=ON") == 1
        assert (
            statements.count(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            == 1
        )
    finally:
        database_engine.dispose()


def test_connections_opened_before_configuration_keep_their_settings(tmp_path):
    """Documented behaviour: configure before the first connection."""

    database_engine = create_engine(f"sqlite:///{tmp_path / 'late.db'}")

    try:
        with database_engine.connect() as connection:
            assert pragma(connection, "foreign_keys") == 0

        configure_sqlite_engine(database_engine)

        with database_engine.connect() as connection:
            # The pooled connection from before is reused unchanged.
            assert pragma(connection, "foreign_keys") == 0

        database_engine.dispose()

        with database_engine.connect() as connection:
            assert pragma(connection, "foreign_keys") == 1
    finally:
        database_engine.dispose()


# --- Foreign keys during migrations ---------------------------------------


def test_foreign_keys_suspended_restores_enforcement(engine):
    with engine.connect() as connection:
        with foreign_keys_suspended(connection):
            assert pragma(connection, "foreign_keys") == 0

        assert pragma(connection, "foreign_keys") == 1


def test_foreign_keys_suspended_reports_violations_and_restores(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE parent (id INTEGER PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE child (id INTEGER PRIMARY KEY, "
            "parent_id INTEGER REFERENCES parent(id))"
        )

    with engine.connect() as connection:
        with pytest.raises(ForeignKeyViolationError, match="child"):
            with foreign_keys_suspended(connection):
                connection.exec_driver_sql("INSERT INTO child VALUES (1, 99)")
                connection.commit()

        assert pragma(connection, "foreign_keys") == 1


def test_foreign_keys_suspended_body_starts_without_a_transaction(engine):
    """Alembic only commits each migration itself on a connection that has no
    transaction open; losing this invariant loses version stamps."""

    with engine.connect() as connection:
        with foreign_keys_suspended(connection):
            assert not connection.in_transaction()


def test_foreign_keys_suspended_never_commits_the_callers_pending_work(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")

    with engine.connect() as connection:
        # Starts a SQLite transaction with a pending write.
        connection.exec_driver_sql("INSERT INTO t VALUES (1)")

        with pytest.raises(RuntimeError, match="outside a transaction"):
            with foreign_keys_suspended(connection):
                pytest.fail("the body must not run")

        assert pragma(connection, "foreign_keys") == 1

        connection.rollback()

        assert connection.exec_driver_sql("SELECT count(*) FROM t").scalar() == 0


def test_foreign_keys_suspended_restores_the_previous_setting(tmp_path):
    # An engine without the ACSIP policy: enforcement is off to begin with
    # and must be left off, not switched on.
    plain_engine = create_engine(f"sqlite:///{tmp_path / 'plain.db'}")

    try:
        with plain_engine.connect() as connection:
            assert pragma(connection, "foreign_keys") == 0

            first_connection = dbapi_id(connection)

            with foreign_keys_suspended(connection):
                assert pragma(connection, "foreign_keys") == 0

            # Left exactly as found: not switched on, not discarded.
            assert not connection.invalidated
            assert dbapi_id(connection) == first_connection
            assert pragma(connection, "foreign_keys") == 0
    finally:
        plain_engine.dispose()


def test_foreign_keys_suspended_rolls_back_a_failed_body_and_restores(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")

    with engine.connect() as connection:
        with pytest.raises(ValueError, match="body failed"):
            with foreign_keys_suspended(connection):
                connection.exec_driver_sql("INSERT INTO t VALUES (1)")
                raise ValueError("body failed")

        assert pragma(connection, "foreign_keys") == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM t").scalar() == 0


def test_foreign_keys_suspended_rejects_writes_left_pending_by_the_body(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")

    with engine.connect() as connection:
        with pytest.raises(RuntimeError, match="left a transaction open"):
            with foreign_keys_suspended(connection):
                connection.exec_driver_sql("INSERT INTO t VALUES (1)")

        assert pragma(connection, "foreign_keys") == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM t").scalar() == 0


def test_foreign_keys_suspended_discards_a_connection_it_cannot_restore(
    engine, monkeypatch, caplog
):
    # previous setting, after switching off, and (wrongly) after restoring
    answers = iter([1, 0, 0])
    monkeypatch.setattr(
        sqlite_support, "_foreign_keys_enabled", lambda _connection: next(answers)
    )

    with engine.connect() as connection:
        with caplog.at_level(logging.ERROR, logger="acsip.database"):
            with foreign_keys_suspended(connection):
                pass

        assert connection.invalidated

    assert "could not be restored" in caplog.text


# --- Runtime database lifecycle -------------------------------------------


def test_initialize_creates_and_shutdown_disposes_an_owned_engine(
    test_database_file,
):
    initialize_database()

    assert database.engine is not None
    assert database.SessionLocal is not None

    disposals = count_disposals(database.engine)

    shutdown_database()

    assert disposals["disposed"] == 1
    assert database.engine is None
    assert database.SessionLocal is None


def test_an_injected_engine_is_not_disposed_by_shutdown(tmp_path):
    injected = create_engine(f"sqlite:///{tmp_path / 'injected.db'}")
    disposals = count_disposals(injected)

    try:
        initialize_database(injected)
        shutdown_database()

        assert disposals["disposed"] == 0
        assert database.engine is None
    finally:
        injected.dispose()


def test_initialize_twice_is_rejected(test_database_file):
    initialize_database()

    with pytest.raises(RuntimeError, match="already initialized"):
        initialize_database()


def test_shutdown_is_idempotent(test_database_file):
    initialize_database()

    shutdown_database()
    shutdown_database()

    assert database.engine is None


def test_failed_initialize_leaves_no_runtime_state(monkeypatch):
    monkeypatch.delenv("ACSIP_ENV", raising=False)
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "acsip.db")

    with pytest.raises(EnvironmentConfigError):
        initialize_database()

    assert database.engine is None
    assert database.SessionLocal is None


def test_session_dependency_requires_initialization():
    with pytest.raises(RuntimeError, match="not initialized"):
        next(get_database_session())


def test_session_from_an_owned_engine_has_the_policy(test_database_file):
    initialize_database()

    sessions = get_database_session()
    session = next(sessions)

    try:
        assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
    finally:
        sessions.close()


def test_application_lifespan_initializes_and_releases_the_database(
    test_database_file,
):
    from app.main import app, health_check

    async def run_lifespan() -> dict:
        async with app.router.lifespan_context(app):
            assert database.engine is not None

            sessions = get_database_session()
            session = next(sessions)

            try:
                return health_check(session=session)
            finally:
                sessions.close()

    result = asyncio.run(run_lifespan())

    assert result["status"] == "healthy"
    assert database.engine is None


# --- Foreign-key failure paths ----------------------------------------------


_seen_dbapi_connections: list = []


def dbapi_id(connection) -> int:
    """Identity of the underlying SQLite connection.

    The object is kept alive for the whole test session: otherwise a
    discarded connection is freed and its replacement can be allocated at the
    same address, which makes an id comparison meaningless.
    """

    dbapi_connection = connection.connection.dbapi_connection
    _seen_dbapi_connections.append(dbapi_connection)

    return id(dbapi_connection)


def fail_on_statement(connection, fragment: str, state: dict) -> None:
    """Make SQLAlchemy-issued statements containing ``fragment`` raise."""

    def raiser(_conn, _cursor, statement, *_args):
        if state["armed"] and fragment in statement:
            raise OperationalError(statement, (), Exception("injected failure"))

    event.listen(connection.engine, "before_cursor_execute", raiser)


def test_failure_to_disable_foreign_keys_is_reported_and_state_kept(
    engine, monkeypatch
):
    # Reads: previous value, value after the OFF (still ON = disabling failed),
    # value while restoring.
    answers = iter([1, 1, 1])
    monkeypatch.setattr(
        sqlite_support, "_foreign_keys_enabled", lambda _connection: next(answers)
    )

    body_ran = []

    with engine.connect() as connection:
        with pytest.raises(RuntimeError, match="Could not disable"):
            with foreign_keys_suspended(connection):
                body_ran.append(True)

        assert body_ran == []
        assert not connection.invalidated

    monkeypatch.undo()

    with engine.connect() as connection:
        assert pragma(connection, "foreign_keys") == 1


def test_error_while_disabling_foreign_keys_leaves_enforcement_on(engine):
    state = {"armed": True}

    with engine.connect() as connection:
        fail_on_statement(connection, "PRAGMA foreign_keys=OFF", state)

        with pytest.raises(OperationalError, match="injected failure"):
            with foreign_keys_suspended(connection):
                pytest.fail("the body must not run")

        state["armed"] = False

        assert pragma(connection, "foreign_keys") == 1
        assert not connection.invalidated


def test_failed_restore_discards_the_connection_and_the_next_one_is_safe(
    engine, caplog
):
    state = {"armed": False}

    with engine.connect() as connection:
        first_connection = dbapi_id(connection)
        fail_on_statement(connection, "PRAGMA foreign_keys=ON", state)

        with caplog.at_level(logging.ERROR, logger="acsip.database"):
            with foreign_keys_suspended(connection):
                # Only the restore step may fail.
                state["armed"] = True

        assert connection.invalidated

    assert "could not be restored" in caplog.text

    # The unsafe (enforcement-off) connection was discarded, not pooled.
    state["armed"] = False

    with engine.connect() as connection:
        assert dbapi_id(connection) != first_connection
        assert pragma(connection, "foreign_keys") == 1


def test_failed_restore_after_a_failing_body_still_discards_the_connection(engine):
    state = {"armed": False}

    with engine.connect() as connection:
        fail_on_statement(connection, "PRAGMA foreign_keys=ON", state)

        with pytest.raises(ValueError, match="migration failed"):
            with foreign_keys_suspended(connection):
                state["armed"] = True
                raise ValueError("migration failed")

        assert connection.invalidated

    state["armed"] = False

    with engine.connect() as connection:
        assert pragma(connection, "foreign_keys") == 1


@pytest.mark.parametrize("outcome", ["success", "body_error", "pending_writes"])
def test_pooled_connection_has_foreign_keys_on_after_every_exit_path(
    engine, outcome
):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")

    with engine.connect() as connection:
        first_connection = dbapi_id(connection)

        try:
            with foreign_keys_suspended(connection):
                if outcome == "body_error":
                    raise ValueError("boom")

                if outcome == "pending_writes":
                    connection.exec_driver_sql("INSERT INTO t VALUES (1)")
        except (ValueError, RuntimeError):
            pass

    # Same pooled connection (nothing needed discarding) and enforcement on.
    with engine.connect() as connection:
        assert dbapi_id(connection) == first_connection
        assert pragma(connection, "foreign_keys") == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM t").scalar() == 0


# --- Restoration: every step must succeed -----------------------------------


def break_connection_method(connection, name: str, state: dict) -> None:
    """Make ``connection.<name>()`` raise while ``state['armed']`` is set."""

    real = getattr(connection, name)

    def broken(*args, **kwargs):
        if state["armed"]:
            raise OperationalError(name, (), Exception(f"injected {name} failure"))

        return real(*args, **kwargs)

    setattr(connection, name, broken)


def test_commit_failing_after_a_successful_readback_discards_the_connection(
    engine, caplog
):
    state = {"armed": False}

    with engine.connect() as connection:
        first_connection = dbapi_id(connection)
        break_connection_method(connection, "commit", state)

        with caplog.at_level(logging.ERROR, logger="acsip.database"):
            with foreign_keys_suspended(connection):
                # The entry commit has already happened; only the commit
                # that ends the restoration may fail, after the PRAGMA and
                # its read-back succeeded.
                state["armed"] = True

        assert connection.invalidated

    assert "injected commit failure" in caplog.text
    assert "could not be restored" in caplog.text

    state["armed"] = False

    # The discarded connection is not handed out again.
    with engine.connect() as connection:
        assert dbapi_id(connection) != first_connection
        assert pragma(connection, "foreign_keys") == 1


@pytest.mark.parametrize("step", ["rollback", "commit"])
def test_failure_of_any_restoration_step_invalidates_the_connection(engine, step):
    state = {"armed": False}

    with engine.connect() as connection:
        first_connection = dbapi_id(connection)
        break_connection_method(connection, step, state)

        with foreign_keys_suspended(connection):
            state["armed"] = True

        assert connection.invalidated

    state["armed"] = False

    with engine.connect() as connection:
        assert dbapi_id(connection) != first_connection
        assert pragma(connection, "foreign_keys") == 1


def test_readback_mismatch_after_restore_invalidates_the_connection(
    engine, monkeypatch
):
    # previous, after switching off, then a wrong value while restoring.
    answers = iter([1, 0, 0])
    monkeypatch.setattr(
        sqlite_support, "_foreign_keys_enabled", lambda _connection: next(answers)
    )

    with engine.connect() as connection:
        with foreign_keys_suspended(connection):
            pass

        assert connection.invalidated


def test_restoration_failure_does_not_mask_the_migration_error(engine):
    state = {"armed": False}

    with engine.connect() as connection:
        break_connection_method(connection, "commit", state)

        with pytest.raises(ValueError, match="migration failed"):
            with foreign_keys_suspended(connection):
                state["armed"] = True
                raise ValueError("migration failed")

        assert connection.invalidated


def test_successful_restoration_keeps_the_original_connection_reusable(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")

    with engine.connect() as connection:
        first_connection = dbapi_id(connection)

        with foreign_keys_suspended(connection):
            assert pragma(connection, "foreign_keys") == 0

        assert not connection.invalidated
        assert dbapi_id(connection) == first_connection
        assert pragma(connection, "foreign_keys") == 1

        connection.exec_driver_sql("INSERT INTO t VALUES (1)")
        connection.commit()

    # Returned to the pool and handed out again, still enforcing.
    with engine.connect() as connection:
        assert dbapi_id(connection) == first_connection
        assert pragma(connection, "foreign_keys") == 1
        assert connection.exec_driver_sql("SELECT count(*) FROM t").scalar() == 1
