"""
Environment isolation for demo, field and test databases (P1.3).

``load_environment()`` locates the project root from the location of
``environment.py``. These tests point that location at a fake project tree
under ``tmp_path``, so every path check runs against throwaway directories and
the real ``data/`` directory is never read, written or modified.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app.core import environment as environment_module
from app.core.environment import EnvironmentConfigError, load_environment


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


def select(monkeypatch, environment: str, database_path) -> None:
    monkeypatch.setenv("ACSIP_ENV", environment)
    monkeypatch.setenv("ACSIP_DATABASE_PATH", str(database_path))


def make_symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create symbolic links here: {exc}")


# --- The test harness itself ----------------------------------------------


def test_harness_resolves_paths_inside_the_fake_project(
    fake_project, monkeypatch
):
    select(monkeypatch, "demo", "data/demo/acsip.db")

    environment, path = load_environment()

    assert environment == "demo"
    assert path == fake_project / "data" / "demo" / "acsip.db"


# --- Demo and field never cross over --------------------------------------


def test_demo_cannot_use_the_field_directory(fake_project, monkeypatch):
    select(monkeypatch, "demo", fake_project / "data" / "field" / "acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_field_cannot_use_the_demo_directory(fake_project, monkeypatch):
    select(monkeypatch, "field", fake_project / "data" / "demo" / "acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


@pytest.mark.parametrize(
    ("environment", "path"),
    [
        ("demo", "data/demo/../field/acsip.db"),
        ("field", "data/field/../demo/acsip.db"),
        ("demo", "data/acsip.db"),
        ("field", "acsip.db"),
    ],
)
def test_relative_escapes_are_rejected(
    fake_project, monkeypatch, environment, path
):
    select(monkeypatch, environment, path)

    with pytest.raises(EnvironmentConfigError):
        load_environment()


# --- Test databases stay outside data/ ------------------------------------


@pytest.mark.parametrize(
    "relative",
    ["data/acsip.db", "data/demo/acsip.db", "data/field/acsip.db"],
)
def test_test_environment_cannot_use_the_data_directory(
    fake_project, monkeypatch, relative
):
    select(monkeypatch, "test", fake_project / relative)

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_test_environment_accepts_a_temporary_directory_outside_data(
    fake_project, monkeypatch
):
    database_path = fake_project / "acsip_test.db"
    select(monkeypatch, "test", database_path)

    environment, path = load_environment()

    assert environment == "test"
    assert path == database_path
    assert path.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert not path.is_relative_to(fake_project / "data")


# --- Symbolic links and junctions -----------------------------------------


def test_symlinked_file_into_another_environment_is_rejected(
    fake_project, monkeypatch
):
    field_database = fake_project / "data" / "field" / "acsip.db"
    field_database.write_bytes(b"")

    make_symlink(fake_project / "data" / "demo" / "link.db", field_database)

    select(monkeypatch, "demo", "data/demo/link.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_symlinked_directory_into_another_environment_is_rejected(
    fake_project, monkeypatch
):
    make_symlink(
        fake_project / "data" / "demo" / "sub",
        fake_project / "data" / "field",
        directory=True,
    )

    select(monkeypatch, "demo", "data/demo/sub/acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_test_database_symlinked_into_data_is_rejected(
    fake_project, monkeypatch, tmp_path
):
    demo_database = fake_project / "data" / "demo" / "acsip.db"
    demo_database.write_bytes(b"")

    link = tmp_path / "outside_link.db"
    make_symlink(link, demo_database)

    select(monkeypatch, "test", link)

    with pytest.raises(EnvironmentConfigError):
        load_environment()


@pytest.mark.skipif(
    sys.platform != "win32", reason="NTFS junctions exist only on Windows"
)
def test_junction_into_another_environment_is_rejected(
    fake_project, monkeypatch
):
    """Written for Windows; NOT executed in the Linux replica."""

    junction = fake_project / "data" / "demo" / "junction"
    result = subprocess.run(
        [
            "cmd",
            "/c",
            "mklink",
            "/J",
            str(junction),
            str(fake_project / "data" / "field"),
        ],
        capture_output=True,
        text=True,
    )

    # Creating a junction needs no special privilege, so a failure here is a
    # real problem and must not be hidden as a skip.
    assert result.returncode == 0, result.stderr

    select(monkeypatch, "demo", "data/demo/junction/acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


@pytest.mark.skipif(
    sys.platform != "win32", reason="Windows path semantics"
)
def test_windows_path_case_and_separators_are_accepted(
    fake_project, monkeypatch
):
    """Written for Windows; NOT executed in the Linux replica.

    NTFS paths are case-insensitive and accept both separators.
    """

    shouted = str(fake_project / "DATA" / "DEMO" / "acsip.db").replace("\\", "/")
    select(monkeypatch, "demo", shouted)

    environment, path = load_environment()

    assert environment == "demo"
    assert path.name.lower() == "acsip.db"


@pytest.mark.skipif(
    sys.platform != "win32", reason="Windows path semantics"
)
def test_windows_path_on_another_drive_is_rejected(fake_project, monkeypatch):
    """Written for Windows; NOT executed in the Linux replica."""

    drive = fake_project.drive
    other = "D:" if drive.upper() != "D:" else "E:"

    select(monkeypatch, "demo", other + "\\data\\demo\\acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()
