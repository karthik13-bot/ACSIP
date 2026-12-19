# ACSIP Project Folder Structure

Version 0.4.1 · Revised draft · 9 December 2026 · Status: **PENDING FINAL APPROVAL** · One repository (monorepo)

Directories are created when first needed. The tree shows the long-term layout; tags give the first use: `[1]` essential Phase 1, `[1o]` optional Phase 1, `[2]` to `[5]` later phases, `[4B]` 3D milestone. An untagged entry inside a tagged folder shares its tag.

```text
acsip/
├── README.md                     # [1] Overview and how to run
├── .env.example                  # [1] Variable names only, no secrets; includes the environment selector
├── .gitignore
├── .github/workflows/            # [1o] Automated lint and test (if hosted on GitHub)
├── docs/                         # [1]
│   ├── architecture/             # Architecture documents
│   ├── decisions/                # Short decision records
│   ├── demo/                     # [1] Demonstration checklist and known limitations
│   ├── api/                      # Device contract and API notes
│   ├── hardware/                 # [2] Wiring, parts, bench results
│   └── validation/               # [2] Calibration and evaluation reports
├── backend/                      # [1]
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── migrations/               # Database schema history
│   ├── seed/venues/              # [1] chepauk.json: values with source and verification state
│   ├── config/                   # [3] readiness.json: versioned experimental thresholds
│   ├── app/
│   │   ├── main.py               # Application assembly
│   │   ├── core/                 # [1] Config, database, security, logging, events, errors
│   │   ├── platform_services/    # [1] Users, sessions, audit, jobs
│   │   ├── modules/
│   │   │   ├── ground_dna/       # [1]
│   │   │   ├── chronos/          # [1]
│   │   │   ├── pitch_twin/       # [4]
│   │   │   ├── weather_intelligence/ # [1]
│   │   │   ├── prediction_engine/ # [3]
│   │   │   ├── computer_vision_engine/ # [3]
│   │   │   ├── sensor_engine/    # [1]
│   │   │   └── alert_centre/     # [1]
│   │   ├── adapters/             # [1] Weather providers, file store, device transports
│   │   ├── scheduler/            # [1] Weather pull loop; more periodic jobs later
│   │   └── worker/               # [3] Vision and prediction job runner
│   └── tests/
│       ├── unit/                 # Per module
│       ├── integration/          # API and database, including environment-safety tests
│       └── fixtures/             # Test data, clearly synthetic
├── frontend/                     # [1]
│   ├── package.json
│   ├── vite.config.ts
│   ├── public/
│   └── src/
│       ├── app/                  # Shell, routing, providers
│       ├── features/             # [1]
│       │   ├── overview/         # [1]
│       │   ├── ground-dna/       # [1]
│       │   ├── chronos/          # [1]
│       │   ├── pitch-twin/       # [1]
│       │   ├── weather-intelligence/ # [1]
│       │   ├── prediction-engine/ # [3]
│       │   ├── computer-vision-engine/ # [3]
│       │   ├── sensor-engine/    # [1]
│       │   ├── alert-centre/     # [1]
│       │   └── auth/             # [1]
│       ├── components/           # Shared UI, including provenance badges
│       ├── charts/               # Shared chart wrappers
│       ├── api/                  # Typed client and fetch hooks; event stream later
│       ├── styles/               # Tailwind setup and design tokens
│       └── lib/                  # Units, time, small helpers
├── firmware/                     # [2]
│   ├── platformio.ini
│   ├── include/                  # Headers and example config (real secrets ignored)
│   ├── src/                      # Main loop and scheduling
│   ├── lib/                      # Sensor drivers, buffer, uplink
│   └── test/
├── simulator/                    # [1]
│   ├── scenarios/                # Rain, drying, sensor fault definitions
│   └── acsip_sim/                # Client of the public ingestion API
├── contracts/                    # [1] Device payload JSON schema, shared by all three clients
├── ml/                           # [3]
│   ├── experiments/              # Offline analysis, not imported by the app
│   └── evaluation/               # Backtest scripts and reports
├── scripts/                      # [1] Create admin, verify fact, register device, reset demo (demo only), backup and restore (per environment)
├── deploy/                       # [2] Reverse proxy and service files
├── e2e/                          # [5] Browser tests (Phase 5)
└── data/                         # [1] Ignored by Git; one directory per environment
    ├── demo/                     # Demo database
    ├── field/                    # Field database
    └── backups/
        ├── demo/                 # Demo backups
        └── field/                # Field backups
```

## Inside one backend module

```text
sensor_engine/
├── router.py        # HTTP endpoints
├── schemas.py       # Pydantic contracts
├── service.py       # Rules; the only public interface to other modules
├── repository.py    # Database queries
├── models.py        # SQLAlchemy tables owned here
└── events.py        # Events published
```

`pitch-twin/` in the frontend starts in Phase 1 (2D sensor positions). The backend `pitch_twin/` module starts in Phase 4. 3D components `[4B]` will sit in `frontend/src/features/pitch-twin/three/`.

Test databases are created in temporary directories outside `data/`. The paths follow Data Flow §1.1.

## Placement rules

| Rule | Reason |
|---|---|
| Code that runs in production lives in `backend/app`, not `ml/` | Experiments stay disposable |
| The simulator never imports backend code | It must behave like a real device |
| `contracts/` changes require a schema version change | Protects deployed firmware |
| No real data or secrets in Git | Confidentiality |
| Module folder names mirror the approved module names | Traceability |
