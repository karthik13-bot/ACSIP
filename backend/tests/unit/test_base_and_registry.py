"""
Shared Base, model registration and model discovery (P1.3).

These tests add only temporary tables to ``Base.metadata`` and remove them
again. They never open a database.
"""

import gc
import sys
import textwrap

import pytest
from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.dialects import sqlite
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateTable

from app.core import model_registry
from app.core.base import NAMING_CONVENTION, Base
from app.core.model_registry import (
    ModelRegistrationError,
    discover_model_modules,
    import_models,
)


@pytest.fixture(autouse=True)
def metadata_is_restored():
    """Remove any table a test adds, and fail if something leaks."""

    tables_before = set(Base.metadata.tables)
    mappers_before = len(Base.registry.mappers)

    yield

    for name in set(Base.metadata.tables) - tables_before:
        Base.metadata.remove(Base.metadata.tables[name])

    gc.collect()

    assert set(Base.metadata.tables) == tables_before
    assert len(Base.registry.mappers) == mappers_before


@pytest.fixture
def temp_models_package(tmp_path, monkeypatch):
    """An importable package whose models.py declares one table on Base."""

    package_name = "acsip_tmp_models_pkg"
    package_dir = tmp_path / package_name
    package_dir.mkdir()

    (package_dir / "__init__.py").write_text("")
    (package_dir / "models.py").write_text(
        textwrap.dedent(
            """
            from sqlalchemy import Column, Integer, Table

            from app.core.base import Base

            tmp_registered = Table(
                "tmp_registered",
                Base.metadata,
                Column("id", Integer, primary_key=True),
            )
            """
        )
    )

    monkeypatch.syspath_prepend(str(tmp_path))

    yield f"{package_name}.models"

    for name in list(sys.modules):
        if name == package_name or name.startswith(package_name + "."):
            del sys.modules[name]


# --- Shared Base -----------------------------------------------------------


def test_base_is_a_single_declarative_base():
    assert issubclass(Base, DeclarativeBase)
    assert Base.metadata is Base.registry.metadata


def test_base_metadata_uses_naming_convention():
    assert dict(Base.metadata.naming_convention) == NAMING_CONVENTION


def test_constraint_and_index_names_follow_convention():
    parent = Table(
        "tmp_parent",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("code", String(10)),
        UniqueConstraint("code"),
    )
    child = Table(
        "tmp_child",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("parent_id", ForeignKey("tmp_parent.id")),
        Column("label", String(10), index=True),
    )

    parent_ddl = str(CreateTable(parent).compile(dialect=sqlite.dialect()))
    child_ddl = str(CreateTable(child).compile(dialect=sqlite.dialect()))

    assert "CONSTRAINT pk_tmp_parent PRIMARY KEY (id)" in parent_ddl
    assert "CONSTRAINT uq_tmp_parent_code UNIQUE (code)" in parent_ddl
    assert "CONSTRAINT pk_tmp_child PRIMARY KEY (id)" in child_ddl
    assert (
        "CONSTRAINT fk_tmp_child_parent_id_tmp_parent "
        "FOREIGN KEY(parent_id) REFERENCES tmp_parent (id)"
    ) in child_ddl
    assert [index.name for index in child.indexes] == ["ix_tmp_child_label"]


# --- Model metadata registration ------------------------------------------


def test_orm_model_registers_on_shared_metadata():
    class TmpOrmModel(Base):
        __tablename__ = "tmp_orm_model"

        id: Mapped[int] = mapped_column(primary_key=True)
        name: Mapped[str] = mapped_column(String(20))

    assert "tmp_orm_model" in Base.metadata.tables
    assert TmpOrmModel.__table__ is Base.metadata.tables["tmp_orm_model"]


def test_import_models_registers_tables(temp_models_package):
    assert "tmp_registered" not in Base.metadata.tables

    metadata = import_models([temp_models_package])

    assert metadata is Base.metadata
    assert "tmp_registered" in Base.metadata.tables


def test_import_models_is_idempotent(temp_models_package):
    import_models([temp_models_package])
    import_models([temp_models_package])

    assert list(Base.metadata.tables).count("tmp_registered") == 1


def test_default_import_uses_registered_module_list(
    temp_models_package, monkeypatch
):
    monkeypatch.setattr(
        model_registry, "MODEL_MODULES", (temp_models_package,)
    )

    import_models()

    assert "tmp_registered" in Base.metadata.tables


def test_import_models_needs_no_environment_configuration(monkeypatch):
    monkeypatch.delenv("ACSIP_ENV", raising=False)
    monkeypatch.delenv("ACSIP_DATABASE_PATH", raising=False)

    assert import_models() is Base.metadata


def test_missing_model_module_raises_registration_error():
    with pytest.raises(ModelRegistrationError, match="acsip_no_such_module"):
        import_models(["acsip_no_such_module.models"])


def test_broken_model_module_raises_registration_error(tmp_path, monkeypatch):
    package_dir = tmp_path / "acsip_tmp_broken_pkg"
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("")
    (package_dir / "models.py").write_text("raise ValueError('boom')\n")
    monkeypatch.syspath_prepend(str(tmp_path))

    try:
        with pytest.raises(ModelRegistrationError, match="boom") as caught:
            import_models(["acsip_tmp_broken_pkg.models"])

        assert isinstance(caught.value.__cause__, ValueError)
    finally:
        for name in list(sys.modules):
            if name.startswith("acsip_tmp_broken_pkg"):
                del sys.modules[name]


# --- Model discovery -------------------------------------------------------


def test_discovery_finds_models_files_in_scanned_directories(tmp_path):
    for relative in (
        "modules/ground_dna/models.py",
        "modules/sensor_engine/models.py",
        "platform_services/users/models.py",
        "platform_services/models.py",
        # Not model modules: wrong name, or outside the scanned directories.
        "modules/ground_dna/schemas.py",
        "modules/ground_dna/not_models.py",
        "core/models.py",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")

    assert discover_model_modules(tmp_path, "app") == [
        "app.modules.ground_dna.models",
        "app.modules.sensor_engine.models",
        "app.platform_services.models",
        "app.platform_services.users.models",
    ]


def test_discovery_tolerates_missing_directories(tmp_path):
    assert discover_model_modules(tmp_path, "app") == []


def test_registry_lists_exactly_the_models_files_on_disk():
    """A forgotten registration, or a stale entry, fails here."""

    assert discover_model_modules() == sorted(model_registry.MODEL_MODULES), (
        "model_registry.MODEL_MODULES must list every models.py under "
        "app/modules and app/platform_services, and nothing else."
    )


# --- Naming convention caveats ---------------------------------------------


def duplicate_names(metadata) -> list[str]:
    """Constraint/index names that appear more than once.

    Index names are unique per database in SQLite; constraint names are
    checked per table.
    """

    seen: dict[tuple, int] = {}

    for table in metadata.tables.values():
        for index in table.indexes:
            key = ("index", index.name)
            seen[key] = seen.get(key, 0) + 1

        for constraint in table.constraints:
            key = ("constraint", table.name, str(constraint.name))
            seen[key] = seen.get(key, 0) + 1

    return sorted(str(key) for key, count in seen.items() if count > 1)


def test_unnamed_check_constraint_is_rejected_at_declaration():
    with pytest.raises(InvalidRequestError, match="explicitly named"):
        Table(
            "tmp_unnamed_check",
            Base.metadata,
            Column("id", Integer, primary_key=True),
            Column("n", Integer),
            CheckConstraint("n > 0"),
        )

    assert "tmp_unnamed_check" not in Base.metadata.tables


def test_named_check_constraint_follows_the_convention():
    table = Table(
        "tmp_named_check",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("n", Integer),
        CheckConstraint("n > 0", name="n_positive"),
    )

    ddl = str(CreateTable(table).compile(dialect=sqlite.dialect()))

    assert "CONSTRAINT ck_tmp_named_check_n_positive CHECK (n > 0)" in ddl


def test_registered_metadata_has_no_duplicate_names():
    assert duplicate_names(import_models()) == []


def test_duplicate_name_helper_detects_composite_index_collisions():
    """Only the first column appears in generated names, so composite indexes
    sharing a first column collide unless they are named explicitly."""

    table = Table(
        "tmp_composite",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("a", Integer),
        Column("b", Integer),
        Column("c", Integer),
    )
    Index(None, table.c.a, table.c.b)
    Index(None, table.c.a, table.c.c)

    assert duplicate_names(Base.metadata) != []


def test_explicitly_named_composite_indexes_do_not_collide():
    table = Table(
        "tmp_composite_named",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("a", Integer),
        Column("b", Integer),
        Column("c", Integer),
    )
    Index("ix_tmp_composite_named_a_b", table.c.a, table.c.b)
    Index("ix_tmp_composite_named_a_c", table.c.a, table.c.c)

    assert duplicate_names(Base.metadata) == []
