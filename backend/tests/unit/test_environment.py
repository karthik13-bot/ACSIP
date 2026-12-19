
import pytest
from pathlib import Path

from app.core.environment import (
    EnvironmentConfigError,
    load_environment,
)


def test_missing_environment(monkeypatch):
    monkeypatch.delenv("ACSIP_ENV", raising=False)
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_invalid_environment(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "production")
    monkeypatch.setenv("ACSIP_DATABASE_PATH", "acsip.db")

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_missing_database_path(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.delenv("ACSIP_DATABASE_PATH", raising=False)

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_demo_database_path(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "data/demo/acsip.db",
    )

    environment, path = load_environment()

    assert environment == "demo"
    assert path.name == "acsip.db"
    assert path.parent.name == "demo"


def test_field_database_path(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "field")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "data/field/acsip.db",
    )

    environment, path = load_environment()

    assert environment == "field"
    assert path.parent.name == "field"


def test_test_database_path(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "test")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "acsip_test.db",
    )

    environment, path = load_environment()

    assert environment == "test"
    assert path.parent == path.parent.resolve()


def test_directory_path_rejected(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "data/demo",
    )

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_invalid_extension_rejected(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "data/demo/acsip.txt",
    )

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_path_traversal_rejected(monkeypatch):
    monkeypatch.setenv("ACSIP_ENV", "demo")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        "data/demo/../field/acsip.db",
    )

    with pytest.raises(EnvironmentConfigError):
        load_environment()


def test_test_database_cannot_use_data_directory(monkeypatch):
    project_root = Path(__file__).resolve().parents[3]

    field_path = (
        project_root / "data" / "demo" / "acsip_test.db"
    )

    monkeypatch.setenv("ACSIP_ENV", "test")
    monkeypatch.setenv(
        "ACSIP_DATABASE_PATH",
        str(field_path),
    )

    with pytest.raises(EnvironmentConfigError):
        load_environment()
