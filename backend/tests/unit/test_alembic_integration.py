"""
Alembic integration with the shared metadata and the environment-aware
database engine (P1.3).

The real ``migrations/env.py`` and ``migrations/script.py.mako`` are used.
Revision files are written to a temporary versions directory and every
database lives in a fake project tree under ``tmp_path``; the real
``migrations/versions`` and ``data/`` directories are never touched.
"""

import gc
import hashlib
import io
import logging
import sqlite3
import sys
import textwrap
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Column, ForeignKey, Integer, String, Table, UniqueConstraint, event

from app.core import database
from app.core import environment as environment_module
from app.core.base import Base
from app.core.environment import EnvironmentConfigError
from app.core.sqlite_support import ForeignKeyViolationError

BACKEND_DIR = Path(__file__).resolve().parents[2]

PARENT_AND_CHILD = """
op.create_table(
    "parent",
    sa.Column("id", sa.Integer(), nullable=False),
    sa.Column("name", sa.String(20), nullable=True),
    sa.PrimaryKeyConstraint("id"),
)
op.create_table(
    "child",
    sa.Column("id", sa.Integer(), nullable=False),
    sa.Column("parent_id", sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(["parent_id"], ["parent.id"], ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id"),
)
op.execute("INSERT INTO parent VALUES (1, 'a'), (2, 'b')")
op.execute("INSERT INTO child VALUES (10, 1), (11, 2)")
"""

RECREATE_PARENT = """
with op.batch_alter_table("parent", recreate="always") as batch:
    batch.alter_column("name", existing_type=sa.String(20), nullable=False)
"""


# --- Fixtures --------------------------------------------------------------


@pytest.fixture(autouse=True)
def metadata_is_restored():
    tables_before = set(Base.metadata.tables)

    yield

    for name in set(Base.metadata.tables) - tables_before:
        Base.metadata.remove(Base.metadata.tables[name])

    gc.collect()

    assert set(Base.metadata.tables) == tables_before


@pytest.fixture
def fake_project(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "project"

    (root / "backend" / "app" / "core").mkdir(parents=True)
    (root / "data" / "demo").mkdir(parents=True)
    (root / "data" / "field").mkdir(parents=True)

    monkeypatch.setattr(
        environment_module,
        "__file__",
        str(root / "backend" / "app" / "core" / "environment.py"),
    )

    return root.resolve()


@pytest.fixture
def demo_database(fake_project, monkeypatch) -> Path:
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "data/demo/acsip.db")

    return fake_project / "data" / "demo" / "acsip.db"


@pytest.fixture
def versions_dir(tmp_path) -> Path:
    directory = tmp_path / "versions"
    directory.mkdir()

    return directory


@pytest.fixture
def engine_events(monkeypatch) -> dict:
    """Count engines created and disposed by migration runs."""

    counts = {"created": 0, "disposed": 0}
    real_create = database.create_database_engine

    def spying_create():
        engine = real_create()
        counts["created"] += 1

        event.listen(
            engine,
            "engine_disposed",
            lambda _engine: counts.__setitem__(
                "disposed", counts["disposed"] + 1
            ),
        )

        return engine

    monkeypatch.setattr(database, "create_database_engine", spying_create)

    return counts


@pytest.fixture
def restore_logging(monkeypatch):
    """Alembic's fileConfig replaces logging handlers; put them back."""

    monkeypatch.setattr(sys, "path", list(sys.path))

    saved = {}

    for name in ("", "alembic", "sqlalchemy.engine"):
        logger = logging.getLogger(name)
        saved[name] = (logger.handlers[:], logger.level, logger.propagate)

    yield

    for name, (handlers, level, propagate) in saved.items():
        logger = logging.getLogger(name)
        logger.handlers[:] = handlers
        logger.setLevel(level)
        logger.propagate = propagate


# --- Helpers ---------------------------------------------------------------


def escape(value: Path | str) -> str:
    return str(value).replace("%", "%%")


def make_config(versions_dir: Path) -> Config:
    """A Config using the real migrations directory, without alembic.ini.

    Without an ini file env.py skips logging configuration, so these tests do
    not disturb pytest's log capture.
    """

    config = Config()
    config.set_main_option("script_location", escape(BACKEND_DIR / "migrations"))
    config.set_main_option("version_locations", escape(versions_dir))
    config.set_main_option("path_separator", "os")

    return config


def write_revision(versions_dir: Path, rev_id: str, down_revision, body: str) -> None:
    indented = textwrap.indent(textwrap.dedent(body).strip("\n"), "    ")

    (versions_dir / f"{rev_id}_test.py").write_text(
        f'"""test revision {rev_id}"""\n'
        "from alembic import op\n"
        "import sqlalchemy as sa\n\n"
        f"revision = {rev_id!r}\n"
        f"down_revision = {down_revision!r}\n"
        "branch_labels = None\n"
        "depends_on = None\n\n\n"
        "def upgrade():\n"
        f"{indented}\n\n\n"
        "def downgrade():\n"
        "    pass\n"
    )


def query(database_file: Path, sql: str) -> list:
    connection = sqlite3.connect(database_file)

    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def file_fingerprint(path: Path) -> tuple:
    stat = path.stat()

    return (
        hashlib.sha256(path.read_bytes()).hexdigest(),
        stat.st_size,
        stat.st_mtime_ns,
    )


# --- Configuration files ---------------------------------------------------


def test_script_template_exists():
    assert (BACKEND_DIR / "migrations" / "script.py.mako").is_file()


def test_alembic_ini_does_not_set_a_database_url():
    active_urls = [
        line
        for line in (BACKEND_DIR / "alembic.ini").read_text().splitlines()
        if line.strip().startswith("sqlalchemy.url")
    ]

    assert active_urls == []


# --- Metadata integration --------------------------------------------------


def test_autogenerate_with_empty_metadata_produces_no_operations(
    demo_database, versions_dir
):
    # Autogenerate raises if env.py provides no MetaData object, so this also
    # proves target_metadata is no longer None.
    script = command.revision(
        make_config(versions_dir),
        message="empty",
        autogenerate=True,
        rev_id="0001",
    )

    source = Path(script.path).read_text()

    assert "op.create_table" not in source
    assert "op.drop_table" not in source
    assert demo_database.exists()


def test_autogenerate_sees_tables_on_the_shared_base(demo_database, versions_dir):
    Table(
        "tmp_parent",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("code", String(10)),
        UniqueConstraint("code"),
    )
    Table(
        "tmp_child",
        Base.metadata,
        Column("id", Integer, primary_key=True),
        Column("parent_id", ForeignKey("tmp_parent.id")),
        Column("label", String(10), index=True),
    )

    config = make_config(versions_dir)

    script = command.revision(
        config, message="create", autogenerate=True, rev_id="0001"
    )
    source = Path(script.path).read_text().replace('"', "'")

    assert "op.create_table('tmp_parent'" in source
    assert "op.create_table('tmp_child'" in source
    assert "op.f('pk_tmp_parent')" in source
    assert "op.f('uq_tmp_parent_code')" in source
    assert "op.f('fk_tmp_child_parent_id_tmp_parent')" in source
    assert "op.f('ix_tmp_child_label')" in source

    command.upgrade(config, "head")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0001",)
    ]

    child_sql = query(
        demo_database, "SELECT sql FROM sqlite_master WHERE name = 'tmp_child'"
    )[0][0]
    assert "CONSTRAINT pk_tmp_child" in child_sql
    assert "CONSTRAINT fk_tmp_child_parent_id_tmp_parent" in child_sql

    # Metadata and database now agree.
    command.check(config)


def test_autogenerate_renders_batch_operations_for_sqlite(
    demo_database, versions_dir
):
    child = Table(
        "tmp_child",
        Base.metadata,
        Column("id", Integer, primary_key=True),
    )

    config = make_config(versions_dir)

    command.revision(config, message="create", autogenerate=True, rev_id="0001")
    command.upgrade(config, "head")

    child.append_column(Column("note", String(5)))

    script = command.revision(
        config, message="add column", autogenerate=True, rev_id="0002"
    )
    source = Path(script.path).read_text()

    assert "batch_alter_table" in source
    assert "add_column" in source


# --- Online migrations -----------------------------------------------------


def test_online_upgrade_commits_changes_and_version(demo_database, versions_dir):
    write_revision(versions_dir, "0001", None, PARENT_AND_CHILD)

    command.upgrade(make_config(versions_dir), "head")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0001",)
    ]
    assert query(demo_database, "SELECT count(*) FROM child") == [(2,)]


def test_batch_migration_preserves_child_rows(demo_database, versions_dir):
    """Recreating a parent table must not cascade-delete its children."""

    write_revision(versions_dir, "0001", None, PARENT_AND_CHILD)
    write_revision(versions_dir, "0002", "0001", RECREATE_PARENT)

    command.upgrade(make_config(versions_dir), "head")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0002",)
    ]
    assert query(demo_database, "SELECT count(*) FROM parent") == [(2,)]
    assert query(demo_database, "SELECT count(*) FROM child") == [(2,)]


def test_foreign_key_enforcement_is_back_on_after_migrating(
    demo_database, versions_dir
):
    write_revision(versions_dir, "0001", None, PARENT_AND_CHILD)
    command.upgrade(make_config(versions_dir), "head")

    engine = database.create_database_engine()

    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    finally:
        engine.dispose()


def test_migration_that_breaks_foreign_keys_is_reported(
    demo_database, versions_dir, engine_events
):
    write_revision(
        versions_dir,
        "0001",
        None,
        PARENT_AND_CHILD + 'op.execute("INSERT INTO child VALUES (12, 99)")\n',
    )

    with pytest.raises(ForeignKeyViolationError, match="child"):
        command.upgrade(make_config(versions_dir), "head")

    assert engine_events == {"created": 1, "disposed": 1}


# --- Migration engine cleanup ---------------------------------------------


def test_engine_is_disposed_after_a_successful_online_run(
    demo_database, versions_dir, engine_events
):
    write_revision(versions_dir, "0001", None, "pass")

    command.upgrade(make_config(versions_dir), "head")

    assert engine_events == {"created": 1, "disposed": 1}


def test_engine_is_disposed_after_a_failing_online_run(
    demo_database, versions_dir, engine_events
):
    write_revision(versions_dir, "0001", None, 'raise RuntimeError("boom")')

    with pytest.raises(RuntimeError, match="boom"):
        command.upgrade(make_config(versions_dir), "head")

    assert engine_events == {"created": 1, "disposed": 1}


@pytest.fixture
def no_engines_or_connections(monkeypatch) -> dict:
    """Fail loudly if anything creates an engine or opens a SQLite connection."""

    import sqlalchemy
    import sqlalchemy.engine

    calls = {"create_engine": 0, "sqlite_connect": 0}

    def guard(name, real):
        def wrapper(*args, **kwargs):
            calls[name] += 1
            raise AssertionError(f"{name} must not be used in offline mode")

        return wrapper

    monkeypatch.setattr(sqlalchemy, "create_engine", guard("create_engine", None))
    monkeypatch.setattr(
        sqlalchemy.engine, "create_engine", guard("create_engine", None)
    )
    monkeypatch.setattr(database, "create_engine", guard("create_engine", None))
    monkeypatch.setattr(sqlite3, "connect", guard("sqlite_connect", None))

    return calls


def test_offline_run_creates_no_engine_and_opens_no_connection(
    demo_database, versions_dir, engine_events, no_engines_or_connections
):
    write_revision(versions_dir, "0001", None, "pass")

    config = make_config(versions_dir)
    config.output_buffer = io.StringIO()

    command.upgrade(config, "base:head", sql=True)

    assert "CREATE TABLE alembic_version" in config.output_buffer.getvalue()
    assert not demo_database.exists()
    assert engine_events == {"created": 0, "disposed": 0}
    assert no_engines_or_connections == {"create_engine": 0, "sqlite_connect": 0}


def test_offline_run_still_validates_the_environment(
    fake_project, versions_dir, engine_events, no_engines_or_connections, monkeypatch
):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "data/field/acsip.db")

    write_revision(versions_dir, "0001", None, "pass")

    config = make_config(versions_dir)
    config.output_buffer = io.StringIO()

    with pytest.raises(EnvironmentConfigError):
        command.upgrade(config, "base:head", sql=True)

    assert config.output_buffer.getvalue() == ""
    assert engine_events == {"created": 0, "disposed": 0}


def test_offline_url_is_the_url_the_engine_would_use(demo_database):
    engine = database.create_database_engine()

    try:
        _environment, path = environment_module.load_environment()

        assert database.build_database_url(path) == engine.url
        assert engine.url.database == str(demo_database)
    finally:
        engine.dispose()


def test_failed_foreign_key_migration_leaves_enforcement_on_for_new_connections(
    demo_database, versions_dir
):
    write_revision(versions_dir, "0001", None, 'raise RuntimeError("boom")')

    with pytest.raises(RuntimeError, match="boom"):
        command.upgrade(make_config(versions_dir), "head")

    engine = database.create_database_engine()

    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    finally:
        engine.dispose()


# --- Environment isolation -------------------------------------------------


def test_migration_refuses_to_run_without_an_environment(
    fake_project, versions_dir, engine_events, monkeypatch
):
    monkeypatch.delenv("ACSIP_ENV", raising=False)
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "data/demo/acsip.db")

    write_revision(versions_dir, "0001", None, "pass")

    with pytest.raises(EnvironmentConfigError):
        command.upgrade(make_config(versions_dir), "head")

    assert engine_events == {"created": 0, "disposed": 0}
    assert sorted((fake_project / "data").rglob("*")) == [
        fake_project / "data" / "demo",
        fake_project / "data" / "field",
    ]


@pytest.mark.parametrize(
    "path", ["data/field/acsip.db", "data/demo/../field/acsip.db"]
)
def test_demo_migration_cannot_target_the_field_database(
    fake_project, versions_dir, engine_events, monkeypatch, path
):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", path)

    write_revision(versions_dir, "0001", None, "pass")

    with pytest.raises(EnvironmentConfigError):
        command.upgrade(make_config(versions_dir), "head")

    assert engine_events == {"created": 0, "disposed": 0}
    assert list((fake_project / "data" / "field").iterdir()) == []


def test_demo_migration_leaves_the_field_database_untouched(
    fake_project, demo_database, versions_dir
):
    field_directory = fake_project / "data" / "field"
    field_database = field_directory / "acsip.db"

    connection = sqlite3.connect(field_database)
    connection.execute("CREATE TABLE sentinel (id INTEGER)")
    connection.execute("INSERT INTO sentinel VALUES (1)")
    connection.commit()
    connection.close()

    before = (
        file_fingerprint(field_database),
        sorted(path.name for path in field_directory.iterdir()),
    )

    write_revision(versions_dir, "0001", None, PARENT_AND_CHILD)
    command.upgrade(make_config(versions_dir), "head")

    after = (
        file_fingerprint(field_database),
        sorted(path.name for path in field_directory.iterdir()),
    )

    assert demo_database.exists()
    assert after == before


def test_field_migration_touches_only_the_field_database(
    fake_project, versions_dir, monkeypatch
):
    monkeypatch.setenv("ACSIP_ENV", "field")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "data/field/acsip.db")

    write_revision(versions_dir, "0001", None, "pass")
    command.upgrade(make_config(versions_dir), "head")

    assert (fake_project / "data" / "field" / "acsip.db").exists()
    assert list((fake_project / "data" / "demo").iterdir()) == []


def test_a_database_url_in_the_ini_cannot_redirect_a_migration(
    demo_database, versions_dir, tmp_path
):
    decoy = tmp_path / "decoy.db"

    config = make_config(versions_dir)
    config.set_main_option("sqlalchemy.url", escape(f"sqlite:///{decoy}"))

    write_revision(versions_dir, "0001", None, "pass")
    command.upgrade(config, "head")

    assert not decoy.exists()
    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0001",)
    ]


def test_the_selected_environment_and_database_are_logged(
    demo_database, versions_dir, caplog
):
    write_revision(versions_dir, "0001", None, "pass")

    with caplog.at_level(logging.INFO, logger="alembic.env"):
        command.upgrade(make_config(versions_dir), "head")

    assert "environment=demo" in caplog.text
    assert str(demo_database) in caplog.text


# --- Logging ---------------------------------------------------------------


def test_running_alembic_with_the_real_ini_keeps_existing_loggers_enabled(
    demo_database, versions_dir, restore_logging
):
    sentinel = logging.getLogger("acsip.sentinel_logger")
    sentinel.disabled = False

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("version_locations", escape(versions_dir))

    command.revision(config, message="empty", autogenerate=True, rev_id="0001")

    assert sentinel.disabled is False


# --- Version stamp and partial failure --------------------------------------

CREATE_T1 = 'op.create_table("t1", sa.Column("id", sa.Integer(), nullable=False))'
CREATE_T2 = 'op.create_table("t2", sa.Column("id", sa.Integer(), nullable=False))'
CREATE_T3 = 'op.create_table("t3", sa.Column("id", sa.Integer(), nullable=False))'
FAIL = 'raise RuntimeError("deliberate failure")'


def table_names(database_file: Path) -> set[str]:
    rows = query(database_file, "SELECT name FROM sqlite_master WHERE type='table'")

    return {name for (name,) in rows}


def test_partial_failure_keeps_completed_revisions_and_their_stamp(
    demo_database, versions_dir
):
    """Same outcome as running Alembic without the foreign-key suspension:
    each completed migration is committed together with its version stamp, so
    the database is consistent and the upgrade can simply be re-run."""

    write_revision(versions_dir, "0001", None, CREATE_T1)
    write_revision(versions_dir, "0002", "0001", CREATE_T2)
    write_revision(versions_dir, "0003", "0002", FAIL)

    config = make_config(versions_dir)

    with pytest.raises(RuntimeError, match="deliberate failure"):
        command.upgrade(config, "head")

    assert table_names(demo_database) == {"alembic_version", "t1", "t2"}
    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0002",)
    ]

    # Fix the failing revision and run again: the upgrade resumes at 0003.
    write_revision(versions_dir, "0003", "0002", CREATE_T3)

    command.upgrade(config, "head")

    assert table_names(demo_database) == {"alembic_version", "t1", "t2", "t3"}
    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0003",)
    ]


def test_stamp_and_downgrade_move_the_version(demo_database, versions_dir):
    write_revision(versions_dir, "0001", None, CREATE_T1)
    write_revision(versions_dir, "0002", "0001", CREATE_T2)

    config = make_config(versions_dir)

    command.stamp(config, "0001")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0001",)
    ]

    command.upgrade(config, "head")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0002",)
    ]

    # The test revisions have a no-op downgrade; only the stamp moves.
    command.downgrade(config, "0001")

    assert query(demo_database, "SELECT version_num FROM alembic_version") == [
        ("0001",)
    ]
