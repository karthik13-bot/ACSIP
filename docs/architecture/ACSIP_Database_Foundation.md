# ACSIP Database Foundation

Milestone P1.3 · Working baseline: Architecture v0.4.1 · Status: **implemented, pending owner review**

Scope: the shared SQLAlchemy model foundation, model registration, Alembic metadata integration and the SQLite connection policy. It adds **no tables and no business models**. Sensor, weather, GroundDNA and other models arrive with their own milestones once their data contracts exist.

Related: [Data Flow §1.1 (database environments)](ACSIP_Data_Flow.md) · [Data Flow §7 (schema)](ACSIP_Data_Flow.md) · [System Architecture §7 and §9](ACSIP_System_Architecture.md)

## 1. Files

| File | Role |
|---|---|
| `backend/app/core/base.py` | The single declarative `Base`, its `MetaData` and the constraint naming convention |
| `backend/app/core/model_registry.py` | Explicit list of model modules (`MODEL_MODULES`), `import_models()`, `discover_model_modules()` |
| `backend/app/core/sqlite_support.py` | SQLite connection policy and the foreign-key suspension used by migrations |
| `backend/app/core/database.py` | Existing interfaces unchanged; adds `build_database_url()`; `create_database_engine()` applies the connection policy |
| `backend/app/core/environment.py` | Unchanged. Still the only place that chooses the database |
| `backend/migrations/env.py` | Uses the shared metadata and the environment-aware engine |
| `backend/alembic.ini` | No database URL (see §5) |

## 2. Shared Base

All ACSIP tables are declared on `app.core.base.Base` (SQLAlchemy 2.0 `DeclarativeBase`). Importing `base.py` never opens a database or reads the environment configuration.

Constraint and index names follow a naming convention so that Alembic can alter or drop them later, particularly in SQLite batch mode:

| Kind | Pattern |
|---|---|
| Primary key | `pk_<table>` |
| Foreign key | `fk_<table>_<column>_<referred table>` |
| Unique | `uq_<table>_<column>` |
| Check | `ck_<table>_<constraint name>` |
| Index | `ix_<table>_<column>` |

Treat the convention as part of the schema contract. Once a migration has been applied to a field database, changing it renames constraints in later autogenerate runs.

Caveats that follow from the convention (tested in `test_base_and_registry.py`):

* **Every `CheckConstraint` must have an explicit `name=`.** An unnamed one raises `InvalidRequestError` when the table is declared, i.e. when the model module is imported, so the mistake cannot reach a migration. `Boolean`/`Enum` columns emit no CHECK by default; with `create_constraint=True` they also need `name=`.
* **Composite indexes, unique constraints and foreign keys must be named explicitly.** Generated names contain only the first column, so two composite indexes starting with the same column get the *same* name. A test checks the registered metadata for duplicate names.
* Alembic autogenerate does **not detect a CHECK constraint added to an existing table**; write that migration by hand with `batch_alter_table`. New tables with named CHECKs are rendered correctly.

Recommended style for new models: SQLAlchemy 2.0 typed declarations (`Mapped[...]`, `mapped_column(...)`). Column-level conventions (for example UTC timestamps, provenance columns) are deliberately **not** fixed here; they belong to the first real data contract.

## 3. Model registration

Alembic autogenerate only sees tables whose modules have been imported. Registration is explicit:

1. A module's tables live in a file named `models.py`, for example `app/modules/ground_dna/models.py`, or under `app/platform_services/`.
2. Add its dotted path to `MODEL_MODULES` in `app/core/model_registry.py`.
3. `migrations/env.py` calls `import_models()`, which imports every listed module and returns `Base.metadata`.

Rules:

* A listed module that cannot be imported raises `ModelRegistrationError` naming the module. It is never skipped.
* `discover_model_modules()` finds `models.py` files under `app/modules` and `app/platform_services`. A unit test requires the result to equal `MODEL_MODULES`, so a forgotten registration or a stale entry fails the test suite.
* `MODEL_MODULES` is empty in P1.3. Do not add placeholder modules.

## 4. SQLite connection policy (Architecture v0.4.1)

Every connection from `create_database_engine()` sets, on connect:

| Setting | Value | Why |
|---|---|---|
| `busy_timeout` | 5000 ms (`SQLITE_BUSY_TIMEOUT_MS`) | Wait for a lock instead of failing at once. An engineering default, not a validated figure |
| `foreign_keys` | `ON`, then read back | SQLite ignores foreign keys unless enabled on each connection. If the read-back is not `1` the connection fails loudly |
| `journal_mode` | `WAL`, applied only when needed | See below |

### WAL: why it is not simply re-issued on every connection

`journal_mode=WAL` is stored in the database file, so it only has to succeed once. Findings (SQLite 3.45.1, reproduced experimentally):

* Re-issuing it on a database **already in WAL** never failed and never waited, even with another connection writing.
* The **first conversion** (from the default rollback journal) needs an exclusive moment. If another connection holds a read or write transaction it fails immediately with `database is locked`. In the first version of P1.3 that exception escaped the connect handler and broke the connection. In a 16-thread race on a fresh database, 4 connections failed with `busy_timeout=0`, none with 5000 ms.

The policy is therefore: read `PRAGMA journal_mode` first; do nothing if it is `wal`; otherwise attempt the conversion and, if it fails, **log a warning and continue** (the database still works in rollback-journal mode). The conversion is retried on later connections.

Remaining WAL considerations for the field database:

* `-wal` and `-shm` files exist beside the database while it is open. **Backup and restore (P1.9) must not copy the `.db` file alone while the application runs**; use SQLite's online backup API or checkpoint first.
* Use a local disk, not a network share (WAL needs shared memory).
* A long-lived reader can prevent checkpointing and let the `-wal` file grow.
* An engine **injected** into `initialize_database(engine)` is owned by the caller and does not receive the policy automatically; call `configure_sqlite_engine(engine)` before its first connection.

### `configure_sqlite_engine()` called more than once

It registers its connect handler only if the engine does not already have it (`event.contains`), so repeated calls neither duplicate the pragmas nor fail. It only affects connections opened *afterwards*: connections already in the pool keep their settings until `engine.dispose()`. Both behaviours are tested.

## 5. Alembic integration

`migrations/env.py`:

* sets `target_metadata` from `import_models()` (the shared `Base.metadata`);
* calls `load_environment()` before connecting and logs `environment=<name> database=<path>` (logger `alembic.env`). A missing or invalid `ACSIP_ENV` or `ACSIP_DATABASE_PATH` raises before any connection is opened;
* **online** mode creates its engine only through `create_database_engine()` and disposes it in a `finally` block;
* **offline** mode (`--sql`) creates **no engine and opens no connection**: it builds the SQLite URL with `build_database_url()` from the path validated by `load_environment()` (tests assert zero `create_engine` calls and zero `sqlite3.connect` calls, and that the URL equals the one the engine would use);
* ignores any `sqlalchemy.url` setting. `alembic.ini` deliberately has none; a URL there could not redirect a migration;
* uses `render_as_batch=True` so autogenerate renders SQLite-safe batch operations;
* runs online migrations inside `foreign_keys_suspended()` (below);
* loads `alembic.ini` logging with `disable_existing_loggers=False`.

### Why foreign keys are suspended during migrations

SQLite cannot alter many things in place, so batch migrations recreate the table (`DROP TABLE`, rename). With foreign keys enforced this either fails or, where a child table uses `ON DELETE CASCADE`, **silently deletes the child rows while reporting success**. This was reproduced during P1.3 on SQLAlchemy 2.0.59 and 2.1.10.

`foreign_keys_suspended(connection)` contract (revised after review):

1. **Entry**: must be called with no transaction open. If one is open it raises `RuntimeError` *before changing anything* and never commits the caller's pending work.
2. The previous `foreign_keys` value is recorded, the setting is switched off and verified, and the autobegun SQLAlchemy transaction is ended, so the body starts with **no transaction open**. This matters: if a transaction is open when Alembic configures itself, Alembic treats it as external and stops committing per migration. (The first P1.3 version had exactly this defect: after a failure in a later revision it lost the version stamp of the earlier ones. A regression test now covers it.)
3. **Body**: Alembic commits each migration together with its `alembic_version` stamp, exactly as it does without the suspension. After a failure in revision N, revisions before N and their stamp are kept; fixing N and re-running resumes there (tested).
4. **After the body**: if a transaction is left open the pending changes are rolled back and `RuntimeError` is raised; otherwise `PRAGMA foreign_key_check` runs and `ForeignKeyViolationError` is raised if any row violates a constraint. The error text is neutral because violations may pre-date the migration. SQLite DDL is not transactional here, so it means "restore from backup", not "rolled back".
5. **Always (`finally`)**: any open transaction is rolled back and the *previous* value is restored and verified (an engine without the ACSIP policy keeps enforcement off). The connection counts as restored only after rollback, the pragma, its read-back **and the final commit** all succeed; if any step fails, or the read-back differs, the connection is invalidated so it is never returned to the pool, and an error is logged.
6. **Failure to disable** (the pragma raises, or reads back as still on): the same restore step runs, the body never executes, and the error is raised.

Tests cover each failure path with injected faults: exception in the migration body, failure to disable, failure to restore (with and without a failing body), pending writes, and then confirm that the pooled connection, or the replacement for a discarded one, has `foreign_keys=1`.

Always back up the field database before upgrading it.

Offline SQL generation (`--sql`) cannot render batch-style revisions for SQLite; this is an SQLite/Alembic limitation.

## 6. Migration workflow

Run from the `backend/` directory. `ACSIP_DATABASE_PATH` may be relative: it is resolved against the **project root**, not the current directory.

Setup (once): create `data/demo/` and `data/field/` yourself. They are **not** created automatically. `data/` is ignored by Git.

```powershell
cd backend
$env:ACSIP_ENV = "demo"
$env:ACSIP_DATABASE_PATH = "data/demo/acsip.db"

alembic revision --autogenerate -m "describe the change"   # review the generated file
alembic upgrade head
alembic check                                             # metadata and database agree
```

* **Author revisions against `demo` (or `test`), never `field`.** Autogenerate connects to the selected database.
* Review every generated revision. Autogenerate does not detect everything (for example renames).
* To upgrade a real database: back it up, set `ACSIP_ENV=field` and `ACSIP_DATABASE_PATH=data/field/acsip.db`, then `alembic upgrade head`.
* Never run a migration with the environment variables unset: it refuses to start.

## 7. Environment isolation

Unchanged from Data Flow §1.1 and enforced by `load_environment()`:

| Environment | Database location |
|---|---|
| `demo` | inside `data/demo/` only |
| `field` | inside `data/field/` only |
| `test` | a temporary directory, never inside `data/` |

Paths are resolved (symbolic links and junctions followed) before the check, so a link from one environment's directory into another is rejected. Migrations cannot choose a database any other way, and the new tests run migrations in `demo` while a field database exists and assert that it is byte-for-byte unchanged.

"Simulated data never enters field storage" is not enforceable by a milestone with no tables. It is enforced where simulated devices are registered (Sensor Engine, P1.4) and by the origin and evidence-class columns defined by the first data contracts.

## 8. Tests added in P1.3

| File | Covers |
|---|---|
| `test_base_and_registry.py` | Base, naming convention (incl. unnamed CHECK, duplicate names), registration, discovery |
| `test_sqlite_connection_policy.py` | Connection policy, WAL conversion and contention, idempotent configuration, foreign-key suspension, engine and application lifecycle |
| `test_environment_isolation.py` | Cross-environment rejection, symbolic links, (Windows) junctions |
| `test_alembic_integration.py` | Metadata integration, autogenerate, migrations, version stamp and partial failure, engine disposal, environment selection |

Tests use temporary directories only. Isolation tests redirect the project root to a fake tree under `tmp_path`, so the real `data/` directory is never read or written.

## 9. Verification status and limitations

### Verification matrix

Windows results below were confirmed on the project owner's Windows machine (win32, Python 3.12.10, pytest 9.2.0) against the project tree. Linux results are from the reconstructed replica.

| Item | Linux replica | Windows (owner's machine) |
|---|---|---|
| Existing 15 tests unchanged | Passed | Passed (included in the full suite below) |
| Full suite | 115 passed, 3 skipped on SQLAlchemy / Alembic 2.0.0 / 1.16.0, 2.0.20 / 1.12.0, 2.0.36 / 1.14.0 (Python 3.13), 2.0.59 / 1.16.0, 2.1.10 / 1.20.1 | 118 collected: **115 passed, 3 skipped, 0 failed** in 5.18 s |
| Windows-only tests (junction, case/separator, other drive): 3 | **Skipped** (Windows-only) | **Passed** (all 3) |
| Symlink isolation tests (symlinked file, symlinked directory, test database symlinked into `data`): 3 | Passed | **Skipped** (all 3): Windows symlink creation was unavailable because of system privileges or configuration. They are **not** counted as passed |
| Path handling with drive letters, backslashes, `C:\Users\...` | Not applicable | Passed for the cases the tests cover: relative paths written with `/` resolved against the (redirected) project root, `..` escapes rejected, case and separator handling, cross-drive rejection. Backslash-separated relative paths, UNC, mapped drives and 8.3 names are **not** covered |
| Alembic offline migration (`--sql`) | Passed (tests) | Passed (integration-script check reported by the owner) |
| Alembic online migration | Passed (tests) | Passed (integration-script check reported by the owner) |
| SQLite foreign-key suspension and restoration, foreign-key read-back | Passed (tests) | Passed (the tests in the suite, and the integration-script check reported by the owner) |
| `backend/migrations/env.py.backup` recovery file | Not applicable | Unchanged (integration-script check reported by the owner) |
| CRLF files | Patch applied to CRLF originals on Linux | Not covered by the tests; the integrated files were normalised to LF during integration |
| WAL behaviour on the real drive / antivirus / sync tools | Not applicable | The WAL tests in the suite passed (conversion, lock contention, concurrent first connections); behaviour under antivirus, OneDrive and network or sync environments is **not verified** |
| Python, SQLAlchemy, Alembic and bundled SQLite | Linux Python 3.12.3, SQLite 3.45.1 (SQLAlchemy / Alembic as in the sweep above) | Python 3.12.10 and pytest 9.2.0 reported; SQLAlchemy, Alembic and bundled SQLite versions **not reported** |

Scope of the migration checks: `backend/migrations/versions/` is empty, no application schema migration has been created, and the shared Base and model registry contain no business models. The migration results show that the migration environment works; they do **not** mean any application database schema has been migrated.

### Replica limits

* The Linux results come from a **reconstructed replica** built from `ACSIP_P1.3_Review.zip`, **not from the live project tree**. The Windows results in the matrix were run on the project tree.
* The ZIP did not contain `pyproject.toml`/requirements, the real `script.py.mako`, the rest of `tests/` (for example `conftest.py`) or `docs/`. A stock `script.py.mako` and namespace packages were used; the suite also passed with `__init__.py` files present.
* **The project's real SQLAlchemy and Alembic versions have not been reported in this document.** The Linux sweep above is a range check, not confirmation; record the Windows versions from checklist item 1. The existing code already requires SQLAlchemy 2.x (`sessionmaker[Session]` fails on 1.4), and `base.py` raises a clear error on 1.x.

### Windows review (code reading, with the Windows test results noted per row)

| Topic | Assessment | Status |
|---|---|---|
| Relative paths | Resolved against the project root (`Path(__file__).resolve().parents[3]`); `Path` handles `\` and `/`. | **Partly verified on Windows.** The isolation and Alembic tests pass relative paths written with `/` (`data/demo/acsip.db`, and `..` escapes such as `data/demo/../field/acsip.db`) and assert they resolve inside, or are rejected outside, the project root. That root is derived from `environment.__file__`, which the tests redirect to a temporary tree, so the real install location is not what was tested. **Not covered by any test:** backslash-separated relative paths, drive-relative forms (`D:data`), and a relative path for the `test` environment (resolved against the temporary directory; the tests use absolute paths there) |
| Case and drive letters | `Path.is_relative_to` on Windows compares case-insensitively, so `DATA\DEMO` is accepted; a path on another drive is not relative to `data\<env>` and is rejected. Two Windows-only tests encode this. | Based on Python's documented `PureWindowsPath` behaviour; both tests **passed on Windows** |
| Symlinks | Creating them on Windows needs Developer Mode or elevation, so those three tests skip on a default Windows setup. They are not the protection that matters there. | Linux: run and passing. Windows: the 3 symlink tests were **skipped** (no symlink privilege), so symlink handling is **unverified on Windows** |
| Junctions | The junction test (`mklink /J`) is the relevant protection on Windows. It relies on `Path.resolve()` following junctions (it uses the OS final-path lookup). A failure to create the junction now **fails** the test instead of skipping. | **Passed on Windows** |
| Short (8.3) names, mapped or UNC drives, OneDrive-redirected folders | `resolve()` is applied to both the database path and the allowed directories, so they should compare consistently, but this is not guaranteed for redirected or network locations. | **Untested assumption** |
| SQLite URL | Built as a `URL` object (not a string), so backslashes and `C:` need no escaping. Offline mode passes the same object to Alembic. | Reasoned; the URL form is verified on Linux only |
| WAL | Supported on local NTFS. Risks that cannot be tested here: antivirus or sync tools briefly locking `-wal`/`-shm`, WAL on OneDrive/network folders (not supported), open handles preventing file deletion while an engine is undisposed. `busy_timeout` and the tolerant WAL conversion reduce, but do not remove, the first two. | **Untested**; Linux results show lock behaviour on SQLite 3.45.1 only |
| Test hygiene | The tests create databases only under pytest's `tmp_path`, dispose engines in fixtures or `finally` blocks, and close raw `sqlite3` connections in `finally` blocks or straight after use. | **Verified on Windows:** the suite ran to completion with 0 failed, including tests that reopen a database file after disposing or discarding a connection, and tests that count engine disposal (`engine_events`, the `engine_disposed` event). **Inferred from code inspection only:** that every raw connection is closed on every path. **Not verified:** that temporary files and directories were actually removed, including `-wal` and `-shm` files. Pytest ignores errors while removing old temporary directories, so a passing run does not show they were removed, and no test asserts it. The reported summary lists no failures and does not report warnings or teardown errors separately |

Windows behaviour is established only by the results in the verification matrix. Rows marked untested or unverified remain open, and nothing in this document claims production readiness.

### Windows verification checklist

Run in the real project, from `backend`. The Windows results fall into three groups, which are not interchangeable:

* **Integration-script migration checks (reported by the owner as passed):** offline migration, online migration, foreign-key suspension and restoration, foreign-key read-back, and `env.py.backup` unchanged. The exact commands, environment and output of these checks are not recorded in this document, so they are not counted as the manual checklist steps below.
* **Automated test suite (reported):** item 2 below was run: 118 collected, 115 passed, 3 skipped, 0 failed. The three Windows-only tests ran and passed; the three skipped tests are the symlink tests.
* **Not separately executed or not reported:** items 3 to 5 in the manual form written below; the SQLAlchemy, Alembic and SQLite versions and `pip freeze` from item 1 (only Python 3.12.10 and pytest 9.2.0 were reported); the three symlink tests (skipped). The WAL and concurrency tests inside the suite passed, but that is not the manual check in item 4.

1. `python -c "import sys, sqlite3, sqlalchemy, alembic; print(sys.version, sqlite3.sqlite_version, sqlalchemy.__version__, alembic.__version__)"` and `pip freeze` (report the output). *Partly reported (Python, pytest).*
2. `python -m pytest tests -q -rs` (the three Windows-only tests should run, not skip; report any skip reason and any failure with its output). *Done.*
3. Create `data\demo` manually, set `ACSIP_ENV=demo`, run `alembic current` and `alembic upgrade head` (still no tables until real models exist); confirm the log line `environment=demo database=...`. *Not reported in this form.*
4. Open the demo database twice at once and confirm `PRAGMA journal_mode` returns `wal`. *Not reported in this form.*
5. Run `alembic upgrade head --sql` with `ACSIP_ENV=demo` and confirm no database file is created. *Not reported in this form.*
