import os
import tempfile
from pathlib import Path
from typing import Literal

Environment = Literal["demo", "field", "test"]


class EnvironmentConfigError(RuntimeError):
    """Raised when ACSIP environment configuration is invalid."""


def load_environment() -> tuple[Environment, Path]:

    project_root = Path(__file__).resolve().parents[3]

    raw_environment = os.getenv("ACSIP_ENV")
    raw_database_path = os.getenv("ACSIP_DATABASE_PATH")

    # Validate environment
    if not raw_environment:
        raise EnvironmentConfigError("ACSIP_ENV is required.")

    if raw_environment not in ("demo", "field", "test"):
        raise EnvironmentConfigError(
            f"Invalid ACSIP_ENV: {raw_environment}"
        )

    # Validate database path
    if not raw_database_path:
        raise EnvironmentConfigError(
            "ACSIP_DATABASE_PATH is required."
        )

    environment: Environment = raw_environment

    database_path = Path(raw_database_path)

    # Resolve relative paths
    if not database_path.is_absolute():
        if environment == "test":
            database_path = Path(tempfile.gettempdir()) / database_path
        else:
            database_path = project_root / database_path

    # Resolve symlinks and junctions
    database_path = database_path.resolve()

    # Reject directory paths
    if database_path.exists() and database_path.is_dir():
        raise EnvironmentConfigError(
            "Database path cannot be a directory."
        )

    # Validate database extension
    if database_path.suffix.lower() != ".db":
        raise EnvironmentConfigError(
            "Database file must use the .db extension."
        )

    # Validate filename
    if not database_path.name:
        raise EnvironmentConfigError(
            "Database filename is required."
        )

    data_directory = (project_root / "data").resolve()

    # Environment isolation
    if environment == "test":

        allowed_directory = Path(tempfile.gettempdir()).resolve()

        if database_path.is_relative_to(data_directory):
            raise EnvironmentConfigError(
                "Test database must be outside the data directory."
            )

    else:

        allowed_directory = (
            project_root / "data" / environment
        ).resolve()

    # Enforce permitted directory
    if not database_path.is_relative_to(allowed_directory):
        raise EnvironmentConfigError(
            f"Database path must be inside {allowed_directory}"
        )

    return environment, database_path