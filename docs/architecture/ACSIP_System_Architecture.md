# ACSIP System Architecture

**Autonomous Cricket Surface Intelligence Platform**
Version 0.4.1 · Revised draft · 9 December 2026 · Status: **PENDING FINAL APPROVAL**
Changes from v0.4: [Revision Summary](ACSIP_Revision_Summary.md)

Companion documents: [Module Architecture](ACSIP_Module_Architecture.md) · [Data Flow](ACSIP_Data_Flow.md) · [Technology Stack](ACSIP_Technology_Stack.md) · [Development Roadmap](ACSIP_Development_Roadmap.md) · [Folder Structure](ACSIP_Project_Folder_Structure.md)

## 0. Review summary

ACSIP is proposed as a **modular monolith**: one FastAPI backend, one React web application, one SQLite database, ESP32 nodes and a sensor simulator that both use the same ingestion API.

Three findings shape the design more than any technology choice:

1. **Prediction needs ground truth.** Without reference measurements (for example gravimetric moisture or impact hardness) nothing can be calibrated or validated. Manual observation entry is therefore essential in Phase 1, and soil-moisture prediction is [conditional](ACSIP_Module_Architecture.md) on calibrated references and enough history.
2. **Maintenance actions drive pitch condition.** Watering, rolling, mowing and covering must be logged. A model that sees weather but not covers or watering will be wrong.
3. **In-pitch sensing may not be permissible or practical on a match strip.** The design supports practice strips, test plots and insert-read-remove survey measurements. The ground authority must confirm what is allowed.

"Autonomous" in this draft means unattended collection, processing and alerting. ACSIP does **not** control irrigation or machinery.

### Requirement coverage

| Brief item | Where |
|---|---|
| A High-level, D Backend, C Frontend | This document §3 to §5 |
| F Hardware, G Communication | This document §6, §7 |
| L Security, M Reliability, N Scalability | This document §8 to §10 |
| B Modules, I AI, J Computer vision, K Digital twin | Module Architecture |
| E Database, H Pipeline, data sources | Data Flow |

### Two different milestones

| | **M1: Software Demonstrator** (end of Phase 1) | **M2: Physical IoT Prototype** (end of Phase 2) |
|---|---|---|
| Data source | Simulated sensors on a representative Chepauk strip; real Chennai weather | At least one real ESP32 node on an authorised surface |
| Hardware | None | Sensors, enclosure, power, network |
| Site | Chepauk profile | Chepauk only with permission; otherwise a separate, named test site |
| Database | Demo database (a field database for real records also exists, with no sensor readings) | Field database, now receiving sensor readings |
| UI marking | Persistent banner: `SIMULATED SENSOR DATA - not measurements from Chepauk` | Site, origin, evidence class and calibration state |
| Shows that | The software pipeline works end to end | Real readings arrive reliably and calibration is documented |
| Does **not** show | Anything about sensors, pitches, field reliability or prediction | Prediction accuracy, or suitability for match strips |

The simulator remains available after M2 for testing, against the demo database only.

### Chepauk and the Experimental Test Site

The first development and demonstration target is **M. A. Chidambaram Stadium (Chepauk), Chennai, Tamil Nadu, India**. It is the only initial reference venue.

| | **Chepauk** (reference venue) | **Experimental Test Site** (only if needed, Phase 2) |
|---|---|---|
| Role | Initial GroundDNA profile; software demonstration context | Physical sensor experiments when Chepauk access is unavailable |
| Record type | `venues.kind = stadium` | `venues.kind = test_site`, under its real name and location |
| Venue information shown | Only verified public information or authorised measurements | The project's own measurements |
| Physical measurements | Only with a recorded authorisation | Recorded against the test site |
| Presented as Chepauk | Yes, within the rule above | **Never** |

Two things appear in the Chepauk context without being Chepauk information, and are always labelled: simulated sensor data (demo database only) and external weather-provider data.

Not assumed: access to the ground or its sensor systems; any pitch measurement, soil property or preparation record; a surveyed strip, its orientation or the number of strips; any history without a source.

Consequences:

- Live weather requests are not enabled until the venue coordinates are verified and the weather provider's terms are confirmed.
- Standard pitch dimensions are a playing-conditions standard. They are kept separate from any survey of an actual Chepauk strip, which does not exist in this project.
- Unknown or unverified profile fields are shown as "Not recorded" or "Pending verification", never as facts.
- Without authorised measurements, ACSIP produces **no** soil-moisture prediction for Chepauk.
- No affiliation with the ground's operator or any cricket body is assumed. Their logos and any suggestion of endorsement are excluded unless the owner confirms authorisation.
- Every record is tied to a venue, so more venues can be added later as data.

## 1. Goals and non-goals

**Long-term goals:** collect and store pitch-related data with clear provenance; show current condition and history per strip; estimate near-term change in *measurable* quantities where the evidence supports it; visualise condition spatially; raise alerts on abnormal data and device failure.

**Non-goals for the prototype:** predicting match outcomes, ball behaviour (pace, bounce, spin, seam), or team strategy; controlling equipment; native mobile apps; multi-organisation tenancy; microservices.

### Phase 1 scope in brief

| Essential (M1 is not complete without it) | Optional (only after essentials are accepted) |
|---|---|
| Single-admin login; Chepauk profile and reference strip; Chennai weather; manual and historical condition records; ingestion API with validation; simulator; reading history chart; 2D strip with sensor positions; threshold alerts and rule-based condition indicators | CSV import of history; combined timeline; live push updates; extra simulator scenarios; richer alert rules |

Details are in the [Development Roadmap](ACSIP_Development_Roadmap.md). All eight modules stay in the long-term architecture; most are partial or absent in Phase 1.

## 2. Architecture principles

| ID | Principle |
|---|---|
| P1 | Every value carries its **venue, origin and evidence class**. Simulated data can never become unlabelled. |
| P2 | Raw data is immutable. Corrections and calibrations create new derived values. |
| P3 | Unknown is shown as unknown. No silent gap filling or invented spatial detail. |
| P4 | Modules talk through public service interfaces, with no cross-module table access. |
| P5 | External systems (weather, device transport, storage) sit behind adapters. |
| P6 | Start with the simplest method that can be tested; add complexity only with evidence. |

## 3. High-level architecture (A)

This is the **long-term** architecture. The Phase 1 demonstrator is the smaller path: simulator and web forms → FastAPI → SQLite → React.

```mermaid
flowchart LR
  subgraph Sources
    ESP["ESP32 sensor nodes"]
    SIM["Sensor simulator"]
    WX["Weather provider API"]
    IMG["Pitch photographs"]
    MAN["Manual observations<br/>and historical records"]
  end

  subgraph Backend["FastAPI backend (modular monolith)"]
    API["REST API"]
    MOD["Eight domain modules"]
    JOBS["Scheduled jobs"]
  end

  WORKER["Vision and prediction worker"]
  DB[("SQLite")]
  FILES[("Image file store")]
  WEB["React web application"]

  ESP -->|"HTTPS JSON"| API
  SIM -->|"same ingestion API"| API
  IMG -->|"upload via web"| WEB
  MAN -->|"forms and CSV"| WEB
  WEB <-->|"REST"| API
  API --> MOD
  JOBS --> MOD
  JOBS -->|"HTTPS pull"| WX
  MOD <--> DB
  MOD <--> FILES
  WORKER <--> DB
  WORKER <--> FILES
```

**Philosophy mapping**

| Stage | Modules |
|---|---|
| SENSE | Sensor Engine, Weather Intelligence, Computer Vision Engine (capture) |
| UNDERSTAND | GroundDNA, Chronos, Computer Vision Engine (analysis) |
| PREDICT | Prediction Engine |
| SIMULATE | PitchTwin with Prediction Engine |
| INFORM | Alert Centre, web dashboard |

### Key decisions

| ID | Decision | Reason | Alternative and when to revisit |
|---|---|---|---|
| AD-1 | Modular monolith | One team, one deployment, simple testing; module boundaries keep later extraction possible | Microservices, only if modules need independent scaling |
| AD-2 | Separate worker process for vision and heavy prediction (from Phase 3) | CPU-bound work must not stall ingestion | Task queue with a broker, if job volume grows |
| AD-3 | Database-backed job table, no message broker | No extra infrastructure | Redis-based queue later |
| AD-4 | Simulator is an external client | Exercises the real ingestion path, so hardware replaces it without backend change | In-process fake data, rejected because it hides integration faults |
| AD-5 | Local-first deployment (one machine on a LAN), cloud-ready | Suits prototype and ground-side use | Hosted server (see OD-3) |
| AD-6 | Separate demo and field databases, both from Phase 1, selected explicitly by environment configuration (Data Flow §1.1) | Simulated entries cannot enter real history, and demo resets cannot reach real records | Origin filtering alone, which is easier to get wrong |
| AD-7 | Venue-scoped data and APIs from the start; Chepauk is seed data, not code | A second venue becomes a data task | Single-venue shortcuts, which would force a redesign |

## 4. Frontend architecture (C)

A single-page application organised by feature, one folder per core module plus an overview dashboard.

```mermaid
flowchart TD
  SHELL["App shell: routing, auth, venue and strip selector"]
  PAGES["Feature areas: one per module plus Overview"]
  UI["Design system: tokens, cards, charts, badges, pitch canvas"]
  DATA["Data layer: typed API client and fetch hooks"]
  SHELL --> PAGES
  PAGES --> UI
  PAGES --> DATA
  DATA -->|"REST"| BE["FastAPI"]
```

- **State:** selected venue, strip and time range live in the URL so views are shareable. Server data is fetched through small shared hooks. No state or query library in Phase 1.
- **Live updates:** Phase 1 polls at a modest interval. Server-Sent Events can later send "something changed" signals, after which the client refetches.
- **Contract:** TypeScript types are written by hand for the few Phase 1 endpoints; generation from the OpenAPI schema is adopted if they start to drift.
- **Not-yet-built modules:** shown as "Not available yet", never with placeholder figures.
- **Data categories:** external weather and sensor readings sit in separate, labelled panels (see [Data Flow §1](ACSIP_Data_Flow.md)).
- **Performance:** long time series are downsampled by the server. A 3D view, when added, is lazy-loaded.

### Visual design direction

| Element | Proposal |
|---|---|
| Backgrounds | Near-black `#070B14`, panel navy `#0E1626`, raised `#152036` |
| Accents | Cyan `#22D3EE` for live data and focus; electric blue `#3B82F6` for actions |
| Status | Amber and red reserved for warnings and critical alerts only |
| Type | A clean sans for text; tabular numerals for readings |
| Layout | Strip-centred: the pitch view is the anchor, with readings, trend and alerts around it |
| Provenance | Text badge plus line style for simulated, experimental, external and verified data; never colour alone |
| States | Every card designs for loading, empty, stale and error |
| Motion | Only to show change; honours reduced-motion settings |

Colour values are Tailwind theme tokens to be refined; they need contrast checks. Screen mock-ups are a suggested separate task before Phase 1 UI work.

## 5. Backend architecture (D)

```mermaid
flowchart TD
  R["API layer: routers, auth, request validation"]
  S["Service layer: module business rules"]
  RP["Repository layer: SQLAlchemy queries"]
  AD["Adapters: weather provider, file store, device transport"]
  DB[("SQLite")]
  R --> S
  S --> RP
  S --> AD
  RP --> DB
```

- Versioned API under `/api/v1`; device endpoints under `/api/v1/ingest`.
- Pydantic schemas at every boundary; ORM models never returned directly.
- A small **in-process event bus** (`reading.accepted`, `device.silent`, `forecast.updated`, `analysis.completed`) lets Alert Centre (and any later live stream) react without other modules depending on them.
- Alert rules are evaluated on ingestion and device staleness is calculated when read. The only essential scheduled task is the **weather pull**, a small loop inside the API process, which therefore runs as **one process**. A scheduler library is not needed yet.
- Identity, settings, logging and audit are platform services in `platform_services/` and `core/`. They are not new core modules.

## 6. IoT hardware architecture (F)

```mermaid
flowchart LR
  M["Soil moisture probe"] --> E["ESP32"]
  T["Soil temperature probe"] --> E
  A["Air temperature and humidity"] --> E
  RG["Rain gauge, optional"] --> E
  P["Power: mains or battery"] --> E
  E --> B["Local buffer in flash"]
  E -->|"Wi-Fi, HTTPS"| S["ACSIP ingestion API"]
```

**Candidate parts (to be confirmed by bench testing; no accuracy is claimed here)**

| Quantity | Candidate | Notes |
|---|---|---|
| Soil moisture | Capacitive probe; better-grade probe if budget allows | Needs calibration against the actual pitch soil. Studies report that [factory calibrations can be unsuitable for clay-rich soil](https://soil.copernicus.org/preprints/soil-2016-40/). Resistive probes are not proposed (corrosion). |
| Soil temperature | DS18B20 type, sealed | |
| Air temperature and humidity | SHT3x or BME280 class | Needs a ventilated radiation shield |
| Rainfall | Tipping-bucket gauge | One per ground, not per strip |
| Hardness, reference moisture | **Not automated**: impact hammer and soil samples, entered manually | These are the ground truth |

**Node behaviour:** sample, take several readings and keep the median, attach sequence number and time, buffer, send in batches, delete only after acknowledgement. Time is synchronised by NTP.

**Deployment modes**

1. **Fixed node:** practice strip, test plot or pitch margin.
2. **Survey node:** handheld, inserted at marked positions then removed; the position is recorded. This gives spatial coverage with one probe and no permanent installation.

**Engineering notes:** on the original ESP32, ADC2 pins are unavailable while Wi-Fi is active, so analogue probes use ADC1 or an external ADC. Cracking and shrinking clay can break probe contact. Enclosures need weather protection and must be removable before mowing and rolling.

## 7. Communication architecture (G)

| Link | Recommendation | Why | Alternatives considered |
|---|---|---|---|
| Frontend to backend | REST (JSON over HTTPS) | Simple, typed through OpenAPI | GraphQL: unneeded flexibility |
| Live updates to browser | **Polling in Phase 1**, Server-Sent Events later | Polling is enough for a demonstrator; SSE suits one-way updates | WebSocket: only if two-way control appears |
| Backend to database | SQLAlchemy over local file, WAL mode | Approved stack; WAL lets reads continue during writes | PostgreSQL later |
| ESP32 to backend | **HTTPS POST, batched JSON** | No broker, easy to debug, same path as simulator | **MQTT**: better for many nodes or weak links, but adds a broker. Kept as a future adapter (OD-4) |
| Weather API to backend | Scheduled HTTPS pull with caching and retry | Providers are request-based | Webhooks: not generally offered |
| Vision pipeline | Upload, job row, worker, result rows | Decouples slow analysis from requests | Synchronous analysis: blocks the API |

Plain HTTP is acceptable only for bench work on an isolated network.

## 8. Security architecture (L)

### 8.1 Data classification

A project handling rule, not a statement of law. Each venue attribute, observation, event and device carries a `sensitivity`.

| Level | Contains | Default for | Handling |
|---|---|---|---|
| `public` | Information already publicly available and cited: venue name and city, standard pitch dimensions | Set explicitly | May be shown outside the project if the owner chooses |
| `internal` | The project's experimental measurements, simulated data, weather retrieved from the provider, alert settings | Everything not listed elsewhere | Signed-in users only |
| `confidential` | Anything received from, or measured under authorisation of, a venue; the precise location of a private test site; names of people | Authorised venue measurements | Admin only; never in demonstrations or screenshots without the provider's agreement |

Nothing establishes that information about Chepauk's pitch is legally restricted, and the design does not assume it. What a venue shares may carry conditions; record them with the authorisation.

Credentials and tokens are secrets, handled separately from this classification.

### 8.2 Phase 1 authentication: single administrator

| Item | Approach |
|---|---|
| Account | Exactly one admin, created and password-reset by a server-side command. No registration, user screens or email reset. |
| Password | Argon2 hash; delay after repeated failures |
| Session | Random token in an `HttpOnly`, `SameSite=Strict` cookie, stored hashed, with expiry and logout. `Secure` whenever served over HTTPS; disabled only by an explicit localhost setting. |
| Devices | A random token per device, including the simulator; stored hashed; valid only for ingestion for that device |

### 8.3 Phase 1 API practices and access control

| Area | Control |
|---|---|
| Access | Every endpoint needs the admin session, except login, device ingestion and a minimal liveness check. No anonymous or public data access. |
| Authorisation | One shared dependency guards protected routes |
| Venue scoping | Queries require a venue ID; the server checks that strip, device and record belong to it |
| Input | Pydantic validation; request body and batch size limits; SQLAlchemy bound parameters |
| Rate limits | Simple in-process limits on login and ingestion |
| Request forgery | Same origin only (no cross-origin access); `Origin` check on state-changing requests |
| Errors and logs | No stack traces or internal paths in responses; no passwords or tokens in logs |
| Network | Demonstrator listens on localhost only. Any access over a network requires HTTPS. |
| Environment | The environment (`demo`, `field` or `test`) is mandatory configuration with no default; see Data Flow §1.1 |
| API documentation pages | Enabled in development only |
| Origin integrity | Server sets venue, origin and evidence class from the device registration, not from the payload |
| Secrets | Environment variables; ignored config file for firmware; flash encryption considered before field deployment |
| Uploads (later) | Size and type limits, decode and re-encode, strip location metadata, generated filenames |

**Limitations:** one identity gives no separation of duties or per-person accountability. Anyone with access to the computer can read the SQLite file; protect it with operating-system permissions.

### 8.4 Adding role-based access later

Phase 1 prepares with a `users.role` column, the single authorisation dependency, `created_by` on manual records and the `sensitivity` field. Later work: `curator` and `viewer` roles, a role-to-permission map (`confidential` limited to admin and named curators), user management, an audit log and tests per role. **Trigger:** a second person needs access.

### 8.5 Match-related sensitivity (to be checked)
The [ICC Anti-Corruption Code](https://www.icc-cricket.com/news/icc-anti-corruption-code-for-participants) covers misuse of inside information and lists pitch curators among those it binds. Whether it has any bearing on ACSIP's data has **not been established**. Ask the relevant authority before using ACSIP around official matches (OD-8).

## 9. Error handling and reliability (M)

| Failure | Behaviour |
|---|---|
| Wi-Fi or server down | Node buffers and retries with increasing delay; oldest data dropped only when full, and the loss is reported |
| Duplicate upload | Ignored using device, boot ID, sequence and channel |
| Out-of-range or stuck value | Stored with a quality flag, excluded from analysis, alert raised |
| Node silent | Marked stale, then offline, after configurable intervals |
| Device clock invalid | Time quality flagged; server estimates from receive time and uptime where possible |
| Weather API failure | Keep the last retrieval, show its age, record the failure, retry; never fabricate |
| Vision job failure | Job marked failed with reason; image kept; manual retry |
| Database busy | Short transactions, batched inserts, busy timeout |
| Data loss | Backup of database and images by script; scheduled from Phase 2; restore tested in Phase 5 |

API errors use one consistent JSON shape with a code, message and request ID. Logs are structured. A health endpoint reports database, job and weather freshness.

## 10. Scalability and expansion (N)

Illustrative load (an assumption, not a requirement): 4 nodes × 6 channels at one reading per minute is 34,560 rows a day, about 12.6 million a year. At five-minute intervals it is about 2.5 million. SQLite is reasonable for the prototype, with five-minute sampling as the default.

| Trigger | Step |
|---|---|
| An additional venue | Add a venue record, strips and weather location; show the venue selector. No schema or architecture change. |
| Sustained write contention, several venues, or several API instances | Move to PostgreSQL (SQLAlchemy plus migrations) |
| Time-series queries slow despite rollups | Partitioning or a time-series extension |
| Many nodes or unreliable links | MQTT adapter |
| Heavy vision workload | More workers, object storage, GPU only if a trained model justifies it |
| Several organisations | Add organisation scoping and tenancy |

## 11. Risks and limitations

| Risk | Impact | Mitigation |
|---|---|---|
| Too little ground-truth data | No validated predictions | Start manual logging in Phase 1; allow "Prediction not available" as an output |
| Moisture calibration drift and soil variation | Misleading readings | Per-probe, per-soil calibration with versions and periodic re-check |
| Point sensors do not represent a whole pitch | False spatial detail | Show coverage; hatch unmeasured areas |
| Sensors not permitted on match strips | Reduced relevance | Survey mode, practice strips; confirm early |
| A node moved between sites without re-registration | Readings attributed to the wrong place | One registration per site; deployment checklist. Software cannot detect this by itself. |
| No access to Chepauk at all | No Chepauk measurements or predictions | Demonstrator works without it; physical prototype on a labelled test site |
| Demo screenshot read as real Chepauk data | Misinformation, reputational harm | Banner on every screen; no invented observations or history |
| Coastal, monsoon climate | Provider weather may differ at the ground; field hardware exposed to heavy rain | Label provider values; weatherproofing; validate across seasons |
| Lighting changes affect vision | Unrepeatable results | Capture protocol, reference card, quality gate |
| Forecast uncertainty, especially local rain | Prediction error | Keep every retrieval with its time; evaluate by horizon |
| Simulated results mistaken for real | Loss of credibility | Origin labelling enforced in data, API and UI |
| Scope of eight modules | Unfinished prototype | Essential and optional split; phase gates |
| Demonstrator mistaken for a working field system | False expectations | M1 and M2 named separately; banner and separate database |
| Prediction conditions never met | No soil-moisture forecast | Treated as an acceptable, reported outcome |
| Outdoor hardware exposure | Node failure | Enclosures, health monitoring, spares |

## 12. Open decisions

"Owner approval" marks decisions only the project owner can make. Items marked "with architecture" are approved when the architecture is approved.

| ID | Question | Recommendation | Owner approval |
|---|---|---|---|
| OD-1 | Is any authorised access to Chepauk expected? | Assume none; ask the operator before relying on it | Owner to confirm |
| OD-2 | What reference equipment is available (oven and scales, impact hammer, handheld meter)? | At minimum gravimetric sampling | Owner to confirm |
| OD-3 | Local machine or hosted server? | Local first | With architecture |
| OD-4 | HTTP or MQTT for devices? | HTTP | With architecture |
| OD-5 | Weather provider: are Open-Meteo's usage terms and attribution requirements confirmed as applicable to this project? | Open-Meteo is the working assumption for the prototype; adoption depends on this confirmation, and the adapter allows substitution | **Required** (blocks live weather) |
| OD-6 | Firmware framework | PlatformIO with Arduino core; ESP-IDF if low-power control demands it | Before Phase 2 |
| OD-7 | First prediction target | Soil moisture change over 24 and 48 hours, **only if** readiness Stages A and B both pass | With architecture |
| OD-8 | Who may see pitch data around matches? | Admin only until the owner has checked with the relevant authority | **Required** |
| OD-9 | Deadline, team size, hardware budget | Needed to schedule the roadmap | Owner to provide |
| OD-10 | Prediction readiness thresholds | Accept as experimental settings, or change them (Module Architecture §3.2) | **Required** |
| OD-11 | Name and location of the Experimental Test Site, if needed | Decide before Phase 2 | Before Phase 2 |
| OD-12 | Approve `UNVERIFIED` as a fourth evidence class? | Approve | **Required** |
| OD-13 | Which source verifies the Chepauk coordinates and operator? | An official operator source or a documented map check, before the demonstration | **Required** (blocks live weather) |
| OD-14 | Approve the seven proposed Phase 1 dependencies in Technology Stack §2.1? | Approve | **Required** |
| OD-15 | Do "condition indicators" mean readings compared with admin-set thresholds, not a pitch-quality rating? | Yes | **Required** |
