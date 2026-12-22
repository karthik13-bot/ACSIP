"""
SQLite connection policy for ACSIP databases (Architecture v0.4.1).

Every connection made through ``create_database_engine()`` is configured with:

* ``busy_timeout``   - wait for a lock instead of failing immediately.
* ``foreign_keys=ON`` - SQLite ignores foreign keys unless enabled on each
  connection, so this is applied to every new connection and verified.
* ``journal_mode=WAL`` - readers continue while a writer writes. This is a
  property of the database *file* and persists once set, so it is only
  attempted when the file is not already in WAL mode (see ``_ensure_wal``).

Migrations are the one place where foreign-key enforcement is suspended; see
``foreign_keys_suspended``.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger("acsip.database")

# Engineering default, not a validated figure. Revisit with field evidence.
SQLITE_BUSY_TIMEOUT_MS = 5000


class ForeignKeyViolationError(RuntimeError):
    """Raised when a migration leaves rows that violate foreign keys."""


def _journal_mode(cursor) -> str:
    row = cursor.execute("PRAGMA journal_mode").fetchone()

    return str(row[0]).lower() if row else "unknown"


def _ensure_wal(cursor) -> None:
    """
    Put the database in WAL mode if it is not already.

    Re-issuing ``journal_mode=WAL`` on a database that is already in WAL mode
    is harmless, but the first conversion from the default mode needs the
    database to be free of other open transactions and fails immediately with
    "database is locked" otherwise. A connection must not fail to open for
    that reason, so the mode is read first and a failed conversion is logged
    and retried by the next connection. WAL is a concurrency feature, not a
    correctness requirement.
    """

    mode = _journal_mode(cursor)

    if mode == "wal":
        return

    reason = ""

    try:
        row = cursor.execute("PRAGMA journal_mode=WAL").fetchone()
        mode = str(row[0]).lower() if row else "unknown"
    except sqlite3.OperationalError as exc:
        reason = f": {exc}"

    if mode != "wal":
        # Another connection held a transaction, or the file system (for
        # example a network share) cannot use WAL.
        logger.warning(
            "SQLite WAL mode could not be enabled "
            "(journal_mode=%s)%s. Continuing without WAL; the conversion "
            "is retried on later connections.",
            mode,
            reason,
        )


def configure_sqlite_connection(dbapi_connection, connection_record) -> None:
    """
    Apply the ACSIP connection policy to a new DBAPI connection.

    Runs on SQLAlchemy's ``connect`` event, before any transaction is open
    (the pragmas below cannot change inside one). ``busy_timeout`` is set
    first so that every later step waits for locks.
    """

    cursor = dbapi_connection.cursor()

    try:
        cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA foreign_keys=ON")

        enforced = cursor.execute("PRAGMA foreign_keys").fetchone()

        if not enforced or enforced[0] != 1:
            raise RuntimeError(
                "SQLite foreign-key enforcement could not be enabled."
            )

        _ensure_wal(cursor)
    finally:
        cursor.close()


def configure_sqlite_engine(engine: Engine) -> Engine:
    """
    Attach the ACSIP connection policy to ``engine`` and return it.

    Safe to call more than once: the policy is registered only once. It
    applies to connections opened after the call; a connection that is already
    open (or pooled) keeps the settings it was created with until the pool is
    disposed.
    """

    if not event.contains(engine, "connect", configure_sqlite_connection):
        event.listen(engine, "connect", configure_sqlite_connection)

    return engine


def _foreign_keys_enabled(connection: Connection) -> int:
    value = connection.exec_driver_sql("PRAGMA foreign_keys").scalar()

    if value not in (0, 1):
        raise RuntimeError("SQLite foreign keys are not supported here.")

    return int(value)


def _in_sqlite_transaction(connection: Connection) -> bool:
    """True if SQLite itself has a transaction open (pending writes)."""

    return bool(connection.connection.dbapi_connection.in_transaction)


def _restore_foreign_keys(connection: Connection, previous: int) -> None:
    """Put enforcement back as it was; discard the connection if that fails.

    The connection counts as restored only when every step succeeded:
    rollback, the pragma, its read-back and the final commit. If any step
    raises (``Exception`` or not), the connection is invalidated, so it can
    never go back to the pool in an unknown state. Ordinary errors are logged
    and swallowed here so they do not mask an exception from the migration
    body; anything else propagates after the connection has been discarded.
    """

    restored = False

    try:
        # Ends a read-only autobegun transaction, or discards pending work
        # after a failure, so that the pragma below takes effect.
        connection.rollback()

        connection.exec_driver_sql(
            f"PRAGMA foreign_keys={'ON' if previous else 'OFF'}"
        )

        if _foreign_keys_enabled(connection) != previous:
            raise RuntimeError("SQLite foreign-key read-back did not match.")

        connection.commit()

        restored = True
    except Exception:
        logger.exception("Error while restoring SQLite foreign keys.")
    finally:
        if not restored:
            # A connection with the wrong enforcement must never be reused.
            logger.error(
                "SQLite foreign-key enforcement could not be restored; "
                "discarding the connection."
            )
            connection.invalidate()


@contextmanager
def foreign_keys_suspended(connection: Connection) -> Iterator[None]:
    """
    Run a migration with foreign-key enforcement off, then verify and restore.

    SQLite batch migrations recreate tables (``DROP TABLE`` then rename). With
    enforcement on, that either fails or, where a child table uses
    ``ON DELETE CASCADE``, silently deletes the child rows. The recommended
    SQLite procedure is: disable enforcement outside a transaction, migrate,
    run ``PRAGMA foreign_key_check``, re-enable.

    Contract:

    * Must be entered with no SQLite transaction open; otherwise it raises
      before changing anything and never commits the caller's work.
    * The body starts with **no** SQLAlchemy transaction open. Alembic only
      commits each migration itself when it is handed such a connection, so
      this keeps the per-migration commits and version stamps identical to
      running without this wrapper.
    * After the body, an open SQLite transaction means a migration left
      writes pending; they are rolled back and ``RuntimeError`` is raised.
    * ``PRAGMA foreign_key_check`` runs last. A violation raises
      ``ForeignKeyViolationError``. SQLite DDL is not transactional here, so
      that error means "restore from backup", not "rolled back". It may also
      report rows that were already inconsistent before the migration.
    * The previous enforcement setting is restored on every exit path. If it
      cannot be restored the connection is invalidated, never reused.
    """

    if _in_sqlite_transaction(connection):
        raise RuntimeError(
            "foreign_keys_suspended() must be entered outside a "
            "transaction; commit or roll back first."
        )

    previous = _foreign_keys_enabled(connection)

    try:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")

        if _foreign_keys_enabled(connection) != 0:
            raise RuntimeError(
                "Could not disable SQLite foreign keys for the migration."
            )

        # The statements above auto-begin a SQLAlchemy transaction. End it,
        # so the migration tool is not handed an "external" transaction.
        connection.commit()
    except BaseException:
        # Whatever state the pragma is in, put the previous one back (or
        # discard the connection) before reporting the failure.
        _restore_foreign_keys(connection, previous)
        raise

    try:
        yield

        if _in_sqlite_transaction(connection):
            raise RuntimeError(
                "A migration left a transaction open; its pending changes "
                "were rolled back."
            )

        violations = connection.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            tables = sorted({str(row[0]) for row in violations})

            raise ForeignKeyViolationError(
                f"{len(violations)} foreign-key violation(s) found in "
                f"table(s): {', '.join(tables)}. Restore from backup."
            )
    finally:
        _restore_foreign_keys(connection, previous)
