"""
Shared SQLAlchemy declarative base for every ACSIP model.

All ACSIP tables, whichever module owns them, are declared on the single
``Base`` defined here so that Alembic sees one consistent ``MetaData``.

This module deliberately imports nothing from ``app.core.database`` or
``app.core.environment``. Defining models must never open a database or read
the environment configuration.

Requires SQLAlchemy 2.0 or later (``DeclarativeBase``).
"""

from sqlalchemy import MetaData

try:
    from sqlalchemy.orm import DeclarativeBase
except ImportError as exc:  # pragma: no cover - exercised on SQLAlchemy 1.x only
    raise ImportError(
        "ACSIP requires SQLAlchemy 2.0 or later "
        "(sqlalchemy.orm.DeclarativeBase is not available)."
    ) from exc


# Explicit constraint and index names are required so that Alembic can
# reliably alter or drop constraints later, particularly in SQLite batch mode.
# Changing this convention after migrations have been applied to a field
# database renames constraints in every future autogenerate run, so treat it
# as part of the schema contract.
#
# Rules that follow from this convention:
#   * Every CheckConstraint must be given an explicit name
#     (CheckConstraint("x > 0", name="x_positive")). An unnamed one raises
#     InvalidRequestError as soon as the table is declared, i.e. when the
#     model module is imported. Boolean/Enum columns only emit a CHECK when
#     create_constraint=True, and then also need name=.
#   * Composite indexes, composite unique constraints and composite foreign
#     keys must be named explicitly: generated names use only the first
#     column, so two of them sharing a first column would get the same name.
#   * Alembic autogenerate does not detect a CHECK constraint added to an
#     existing table; write that migration by hand (batch_alter_table).
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by all ACSIP models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
