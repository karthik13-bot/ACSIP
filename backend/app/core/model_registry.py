"""
Central, explicit registry of ACSIP model modules.

Importing a module that declares tables on ``app.core.base.Base`` is what adds
those tables to the shared metadata. Alembic autogenerate only sees tables
whose modules have been imported, so every model module must be listed in
``MODEL_MODULES`` below.

Convention
----------
* Each module owns its tables in a file named ``models.py``:
  ``app/modules/<module>/models.py`` or ``app/platform_services/.../models.py``.
* Adding a model module means adding its dotted path to ``MODEL_MODULES``.
* ``discover_model_modules()`` finds ``models.py`` files on disk. A unit test
  compares the result with ``MODEL_MODULES`` so a forgotten registration (or a
  stale entry) fails the test suite instead of silently producing incomplete
  migrations.

The registry is explicit on purpose: nothing is imported unless it is listed.
"""

import importlib
from collections.abc import Iterable
from pathlib import Path

from sqlalchemy import MetaData

from app.core.base import Base

# Dotted paths of every module that declares ACSIP tables.
# Empty in P1.3: no business models exist yet. Do not add placeholders.
MODEL_MODULES: tuple[str, ...] = ()

# Directories under the ``app`` package that may contain ``models.py`` files.
_MODEL_SCAN_DIRECTORIES: tuple[str, ...] = ("modules", "platform_services")


class ModelRegistrationError(RuntimeError):
    """Raised when a registered model module cannot be imported."""


def import_models(modules: Iterable[str] | None = None) -> MetaData:
    """
    Import all registered model modules and return the shared metadata.

    ``modules`` overrides ``MODEL_MODULES`` and exists for tests. Importing a
    module more than once is harmless. A module that cannot be imported raises
    ``ModelRegistrationError`` naming the module; it is never skipped.
    """

    selected = MODEL_MODULES if modules is None else tuple(modules)

    for module_name in selected:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            raise ModelRegistrationError(
                f"Cannot import model module {module_name!r}: {exc}"
            ) from exc

    return Base.metadata


def discover_model_modules(
    package_root: Path | None = None,
    package_name: str | None = None,
) -> list[str]:
    """
    Return dotted paths of the ``models.py`` files found on disk.

    Defaults to the real ``app`` package. The parameters exist so tests can
    scan a temporary directory tree.
    """

    root = Path(package_root) if package_root is not None else Path(__file__).resolve().parents[1]
    name = package_name if package_name is not None else __name__.split(".")[0]

    discovered: list[str] = []

    for directory_name in _MODEL_SCAN_DIRECTORIES:
        scan_directory = root / directory_name

        if not scan_directory.is_dir():
            continue

        for models_file in sorted(scan_directory.rglob("models.py")):
            relative = models_file.relative_to(root).with_suffix("")
            discovered.append(".".join((name, *relative.parts)))

    return sorted(discovered)
