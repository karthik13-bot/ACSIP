# ACSIP Development Roadmap

Version 0.4.1 · Revised draft · 9 December 2026 · Status: **PENDING FINAL APPROVAL**

No dates are given because deadline, team size and hardware budget are not yet known (OD-9). Each phase ends with a review and needs approval before the next.

```mermaid
flowchart LR
  P0["Gate 0: owner approves architecture"] --> P1["1 Software Foundation"]
  P1 --> M1(["M1 Software Demonstrator"])
  M1 --> P2["2 Hardware Integration"]
  P2 --> M2(["M2 Physical IoT Prototype"])
  M2 --> P3["3 Intelligence Engine"]
  P3 --> P4["4 Digital Twin, 2D"]
  P4 --> P5["5 Testing and Validation"]
  P4 -.-> B["4B 3D view, later"]
  M2 -.->|"field data collection continues"| P5
```

**Start long-lead items early:** ground access and permissions, sensor purchase, reference measurements and photo collection. Intelligence quality depends on months of data more than on code. Software tests are written in every phase; Phase 5 is system-level and field validation.

## Phase 1: Software Foundation → M1 Software Demonstrator

Target: Chepauk. **No hardware and no ground access needed.** All sensor data is simulated; weather is external provider data for the Chennai area. Internet is needed only for weather.

```mermaid
flowchart LR
  A["P1.1 Setup"] --> B["P1.2 Backend"]
  B --> C["P1.3 Database"]
  C --> D["P1.4 Simulator pipeline"]
  A --> E["P1.5 Dashboard"]
  D --> F["P1.6 API integration"]
  E --> F
  F --> G["P1.7 Weather"]
  F --> H["P1.8 Charts and indicators"]
  G --> I["P1.9 Demo readiness"]
  H --> I
```

Each milestone is reviewed and accepted before dependent work starts. These are slices of a few modules, **not** full implementations of the eight.

### P1.1 Project structure and environment
| | |
|---|---|
| Objective | A repeatable setup for backend, frontend and simulator |
| Modules | Platform (no domain module) |
| Expected output | Repository tree, pinned dependencies, `.env.example` (environment variable names, including the environment selector), run instructions, empty test suites |
| Dependencies | Architecture and dependency approval; UI mock-ups can run in parallel |
| Testing procedure | Fresh checkout, follow the instructions, run both test runners |
| Completion criteria | Backend and frontend start on a clean machine from the written steps; no secrets in the repository |

### P1.2 Backend foundation
| | |
|---|---|
| Objective | Common behaviour every module relies on |
| Modules | Platform |
| Expected output | FastAPI application, configuration that requires an explicit environment and refuses unsafe database paths, error format, logging, in-process event bus, liveness check, shared authorisation dependency (denies by default) |
| Dependencies | P1.1 |
| Testing procedure | Pytest: configuration errors, environment tests T1 and T2 (Data Flow §1.1), error shape, liveness, a protected sample route |
| Completion criteria | Protected routes refuse unauthenticated requests; errors expose no internals |

### P1.3 Database and data models
| | |
|---|---|
| Objective | Venue-scoped storage with provenance, and the admin login |
| Modules | Platform, GroundDNA, Chronos |
| Expected output | Migrations; separate demo and field databases in separate directories; admin command and login; verification command; Chepauk seed; APIs for profile, observations, history, maintenance |
| Dependencies | P1.2 |
| Testing procedure | Pytest: migrate from empty; login, expiry, failure delay; venue isolation with a fictional second venue in a test database; verification is recorded; unverified Chepauk values not returned as facts |
| Completion criteria | All tests pass; every record has venue, class and sensitivity where defined; unknown fields are empty |

### P1.4 Simulated sensor data pipeline
| | |
|---|---|
| Objective | Move simulated readings through the real ingestion path |
| Modules | Sensor Engine |
| Expected output | Device registration command, ingestion API, validation, simulator with drying and fault scenarios |
| Dependencies | P1.3 |
| Testing procedure | Pytest: bad token, unknown channel, duplicate batch, out-of-range, future time; run simulator and compare sent with stored counts |
| Completion criteria | No duplicates on resend; counts reconcile; every reading is `SIMULATED` and tied to its venue |

### P1.5 Frontend dashboard
| | |
|---|---|
| Objective | The dark dashboard shell and reusable components |
| Modules | Frontend; PitchTwin (2D outline) |
| Expected output | Layout, design tokens, navigation, provenance badges, banner, cards with loading, empty, stale and error states, representative pitch |
| Dependencies | P1.1; approved mock-ups. Can run in parallel with P1.3 and P1.4 |
| Testing procedure | Vitest on badge and banner logic; manual check at phone and desktop widths; contrast check |
| Completion criteria | Components work with empty states and no invented figures; unbuilt modules read "Not available yet" |

### P1.6 API integration
| | |
|---|---|
| Objective | Connect the dashboard to real backend data |
| Modules | GroundDNA, Sensor Engine, PitchTwin, Frontend |
| Expected output | Login screen, Chepauk profile, record forms, latest readings by polling, sensor positions on the 2D pitch |
| Dependencies | P1.3, P1.4, P1.5 |
| Testing procedure | Pytest on the endpoints; manual script on a separate test database with a seeded fictional venue and device: sign in, add a record, see readings update, sign out |
| Completion criteria | Data flows end to end with banner and badges; expired session returns to login |

### P1.7 Weather integration
| | |
|---|---|
| Objective | Show and archive external Chennai weather with full provenance |
| Modules | Weather Intelligence |
| Expected output | Provider adapter, pull loop, `weather_fetches` and `weather_records`, weather panel marked `EXTERNAL` |
| Dependencies | P1.3, P1.6. **Live enablement also needs** verified coordinates (OD-13) and confirmed provider terms (OD-5) |
| Testing procedure | Pytest with mocked responses: success, timeout, bad payload, missing issue time; one manual live request only after both live conditions are met |
| Completion criteria | All provenance fields stored; adapter is the only code that names the provider; outage shows last data with age; panel is visibly separate from sensor data; weather stays disabled, with a visible explanation, until both live conditions are met. If they are not met by P1.9, M1 is accepted with weather marked "not enabled" and tested only with mocked responses. |

### P1.8 Historical charts and condition indicators
| | |
|---|---|
| Objective | Show how readings change and flag values against settings |
| Modules | Chronos, Alert Centre, PitchTwin |
| Expected output | History chart with event markers, historical record list, threshold rules, alerts with acknowledge, condition indicators |
| Dependencies | P1.4, P1.6 |
| Testing procedure | Pytest: threshold crossing, single open alert, auto-resolve, each indicator state; Vitest on chart data shaping; manual chart check with gaps |
| Completion criteria | One alert per breach; gaps remain visible; indicators are never worded as pitch-quality judgements |

### P1.9 Testing and demonstration readiness
| | |
|---|---|
| Objective | Prove the demonstrator is repeatable and honest |
| Modules | All Phase 1 modules |
| Expected output | Passing test suites, demo checklist and script, demo-only reset script, per-environment backup and restore scripts, environment badge, known-limitations note |
| Dependencies | P1.1 to P1.8 |
| Testing procedure | Full test run including environment tests T3 to T7 (Data Flow §1.1); clean-machine rehearsal; walkthrough with network disconnected; review every screen for labels |
| Completion criteria | Rehearsal succeeds from the checklist; no unlabelled data; reset provably cannot modify field data; owner accepts M1 |

### Optional (not part of any completion criteria)

1. CSV import of historical records.
2. Combined timeline of readings, events and records.
3. Extra simulator scenarios (rain, network gaps).
4. Alert duration, hysteresis and cooldown.
5. Server-Sent Events instead of polling.

### Not in Phase 1
Prediction Engine, Computer Vision Engine, condition layers, 3D, scenarios, multiple users, firmware.

## Phase 2: Hardware Integration → M2 Physical IoT Prototype

**Deliverables**
1. Written decision on what may be instrumented: a Chepauk surface with recorded authorisation, or a named Experimental Test Site (OD-11).
2. Bench-tested sensor selection with recorded results.
3. Firmware: sampling, buffering, secure upload, time sync, heartbeat.
4. Moisture calibration procedure using the actual pitch soil, with versioned results.
5. Device health monitoring and failure alerts.
6. Survey-mode position entry.
7. Capture protocol and start of photo collection.
8. Field database receives the first physical readings; scheduled field backups start; the field and demo environments stay separate.
9. If a test site is used: its own venue record, banner and weather location.
10. Rollups, scheduled jobs and TLS deployment.
11. Start of regular independent reference sampling.

**Done when:** a physical node runs unattended for 7 days with measured delivery completeness reported; data buffered during a deliberate network outage arrives afterwards; calibration error against reference samples is documented, whatever it turns out to be.

## Phase 3: Intelligence Engine

**Deliverables**
1. Chronos trend analysis.
2. Weather impact rules.
3. Vision pipeline and worker: quality gate, green cover, texture index, crack candidates, review screen.
4. Prediction Engine readiness evaluation with a screen listing each criterion, its value and threshold.
5. **Only if data readiness is met:** persistence baseline, drying model, model registry, error tracking; prediction alerts only for a model that beats the baseline.
6. GroundDNA derived characteristics; comparisons only once a second venue exists.
7. Forecast alerts.

**Done when:** Stage A and Stage B report correctly for passing and failing test cases; no estimate appears where either fails; any prediction shown has validation status and provenance; vision outputs are compared with a small hand-marked image set and the results reported.

Phase 3 can be completed **without** a soil-moisture model if the data is not yet sufficient. The model then follows when the data passes.

**For Chepauk specifically:** without authorised measurements there, readiness Stage A cannot pass. A model built on a test site is reported as a test-site result only.

**Not promised:** any particular accuracy.

## Phase 4: Digital Twin and Visualisation (2D)

**Deliverables**
1. Grid builder with measured, interpolated and unknown cells.
2. 2D layered pitch with inspection and time slider.
3. Scenario runs, **only if** an evaluated model exists.
4. Visual polish, responsive layouts, accessibility pass.

**Done when:** every coloured cell can be traced to its source; unmeasured areas are visibly unknown; any scenarios are labelled and kept out of history; the 2D view works on a phone-width screen.

### Milestone 4B: 3D view (later)
Starts after the 2D view is accepted, with separate approval. Draws the same twin state on a flat pitch model. Not required for Phase 4 or Phase 5.

## Phase 5: Testing and Validation

**Deliverables**
1. End-to-end and failure-injection tests (network loss, power cycle, bad data, provider outage).
2. Load test at the assumed data rate.
3. Security review and backup restore drill.
4. Field validation: calibration re-check, and, if a model exists, predictions against independent reference measurements and the baseline.
5. User feedback from a curator or groundstaff.
6. Validation report, limitations, user and operator guides.

**Done when:** results are written up, including failures. A model that does not beat the baseline is reported as such and not presented as useful.

## Scope control

| If time or data runs short | Keep | Defer |
|---|---|---|
| Phase 1 | Milestones P1.1 to P1.9 | All optional items |
| Hardware | One calibrated node | Multiple nodes |
| Intelligence | Trends and readiness evaluation | All prediction models |
| Vision | Green cover | Texture and cracks |
| Twin | 2D layers | Scenarios and 3D |
