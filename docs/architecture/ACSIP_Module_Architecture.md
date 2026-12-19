# ACSIP Module Architecture

Version 0.4.1 · Revised draft · 9 December 2026 · Status: **PENDING FINAL APPROVAL** · Covers requirements B, I, J, K

## 1. Module map

```mermaid
flowchart TD
  SE["Sensor Engine"]
  WI["Weather Intelligence"]
  CV["Computer Vision Engine"]
  GD["GroundDNA"]
  CH["Chronos"]
  PE["Prediction Engine"]
  PT["PitchTwin"]
  AC["Alert Centre"]

  GD -.->|"venue and strip identity"| SE
  GD -.-> WI
  GD -.-> CV
  SE --> CH
  WI --> CH
  CV --> CH
  CH --> PE
  GD --> PE
  CH --> PT
  PE --> PT
  CV --> PT
  SE -->|"events"| AC
  WI -->|"events"| AC
  PE -->|"events"| AC
```

### Boundary rules

1. Each module has `router`, `schemas`, `service`, `repository`, `models`.
2. A module reads another module's data only through that module's service.
3. Only the owning module writes its tables.
4. Alert Centre listens to events; no module imports Alert Centre.
5. GroundDNA owns the shared identity of venues and strips.

### Delivery by phase

All eight modules are part of the long-term design. "-" means nothing is built.

| Module | Phase 1 essential | Phase 1 optional | Later |
|---|---|---|---|
| GroundDNA | Chepauk profile, reference strip, observations, historical records, maintenance log | CSV history import | Characteristics (3); comparisons once a second venue exists |
| Sensor Engine | Ingestion, validation, device tokens, simulator | Extra scenarios | Hardware, calibration, health (2) |
| Chronos | Reading chart and historical condition records for the venue | Combined timeline | Rollups (2), trends (3) |
| PitchTwin | 2D strip with sensor positions and latest values | - | 2D layers (4), 3D (milestone 4B) |
| Alert Centre | Threshold alerts, acknowledge, rule-based condition indicators | Duration, hysteresis, cooldown | Device (2), forecast and prediction (3) |
| Weather Intelligence | Chennai current and forecast, archived | - | Impact rules (3) |
| Prediction Engine | - | - | Readiness evaluation and, if data allows, models (3) |
| Computer Vision Engine | - | - | Photo protocol (2), analysis (3) |

## 2. Module specifications (B)

### 2.1 GroundDNA
| | |
|---|---|
| Purpose | Venue and strip profiles, ground history, comparisons |
| Inputs | Profile forms, soil and grass descriptions, maintenance events, match records, imported history |
| Outputs | Profile, characteristic summaries with sample counts, comparison tables |
| Owns | `venues`, `strips`, `ground_profile_attributes`, `maintenance_events`, `matches`, `observations`, `import_batches` |
| Rules | A characteristic shows its source, period and number of records. Comparisons use like-for-like measurement methods, otherwise they are marked "not comparable". |
| Not in scope | An opaque single "ground score" |
| Initial scope | One reference venue: Chepauk. A test site is not a reference venue and is listed separately. Comparisons stay unavailable until a second reference venue exists. |
| Phase | 1 essential: profile, observations, events. 1 optional: CSV import. 3: characteristics. Comparisons: with a second venue |

#### Ground-profile schema

| Record | Fields |
|---|---|
| Venue | id, slug, name, kind (`stadium`, `test_site`), city, region, country, latitude, longitude, location source and verification, timezone, sensitivity |
| Strip | venue, label, type (`representative`, `match`, `practice`, `test_plot`), length, width, geometry basis (`nominal`, `surveyed`) |
| Profile attribute | venue, optional strip, key, value, unit, evidence class, source citation, as-of date, sensitivity, recorded by |

Soil, grass, drainage and similar characteristics are **attributes, not fixed columns**: absent means unknown, and each value keeps its own source.

**Initial Chepauk seed**

Seed values marked "pending" are stored but **not presented as facts** until the admin records a verification with a note (OD-13), using a server-side command built in P1.3. **Live weather requests need verified coordinates and are disabled until then** (Data Flow §5).

| Field | Value | Basis |
|---|---|---|
| Name | M. A. Chidambaram Stadium (Chepauk) | Owner instruction |
| City, region, country | Chennai, Tamil Nadu, India | Owner instruction |
| Coordinates | 13.06278 N, 80.27944 E | [Wikipedia](https://en.wikipedia.org/wiki/M._A._Chidambaram_Stadium); **pending verification** |
| Operator | Tamil Nadu Cricket Association | [Wikipedia](https://en.wikipedia.org/wiki/M._A._Chidambaram_Stadium); **pending verification** |
| Timezone | Asia/Kolkata | Standard for India |
| Standard reference strip | 20.12 m by 3.05 m, `representative`, `nominal` | [ICC clause 6.1](https://www.icc-cricket.com/news/mens-test-match-clause-6-the-pitch): a playing-conditions standard, **not Chepauk information** |
| Soil, grass, drainage, history | **Empty** | No verified source |

**Standard dimensions are not a survey.** The representative strip is a reference shape used for drawing and for sensor positions. It is not stored as a Chepauk profile attribute. A strip with geometry basis `surveyed` may be created only from an actual survey, recorded with its source and, for Chepauk, an authorisation reference. No such survey exists in this project.

#### Adding venues later
Every domain record reaches a venue directly or through a strip or device. APIs and page routes take a venue ID. The venue selector is hidden while there is one venue. Nothing in code refers to Chepauk by name. A test with a second, clearly fictional venue checks that data does not leak between venues.

#### Venue identity rules
1. Readings, observations, events, calibrations and predictions store `venue_id` when created. It is never edited.
2. A device is registered to one venue for its life. Moving hardware to another site means a new registration.
3. A strip, channel or calibration from one venue cannot be used by another.
4. Physical measurements at a `stadium` venue require an authorisation reference (who, when, scope). Without it the server refuses them.
5. No view, rollup or model combines data across venues, except a future comparison that names each venue.
6. A mistaken attribution is corrected by marking the records `rejected` with a reason, not by moving them.

### 2.2 Chronos
| | |
|---|---|
| Purpose | One timeline of everything that happened to a strip; trends and evolution |
| Inputs | Readings, weather, vision results, observations, events |
| Outputs | Aligned time series, rollups, rates of change, timeline view |
| Owns | `reading_rollups` |
| Methods | Time bucketing, rolling median, slope over a window, change detection by simple thresholds |
| Rules | Gaps stay gaps. A trend is reported only when minimum sample count and coverage are met. Simulated and physical series are never merged. |
| Historical records | Each has venue, optional strip, observed date and its precision (day, match, season), description or value, source citation, evidence class and sensitivity. For Chepauk, an unverified record sits in a "pending review" list and is not shown on the timeline or used. None exist at the start. |
| Phase | 1: reading chart (downsampled at query time, no rollup table). 2: rollups. 3: trend analysis |

### 2.3 PitchTwin
| | |
|---|---|
| Purpose | Spatial representation of a strip in 2D and 3D, condition layers, scenarios |
| Inputs | Strip geometry, positioned readings, vision grids, predictions |
| Outputs | Layered grid with per-cell status, scenario results |
| Owns | `scenarios` |
| Phase | 1: 2D strip with sensor positions (frontend only). 4: 2D condition layers and scenarios. Milestone 4B: 3D |

### 2.4 Weather Intelligence
| | |
|---|---|
| Purpose | External current and forecast weather for a venue's area, and its likely influence |
| Inputs | Provider API for the venue coordinates (Chennai); later, optional on-site air sensor and rain gauge |
| Chennai context | Times in Asia/Kolkata. The northeast monsoon, October to December, is [Tamil Nadu's main rainy season](https://mausam.imd.gov.in/chennai/mcdata/ne_monsoon_2025.pdf). The venue is near Marina Beach, so a gridded forecast may not match conditions at the ground. |
| Outputs | Current estimates and forecasts with provenance; derived drying indicators (Phase 3) |
| Owns | `weather_fetches`, `weather_records` |
| Rules | Provider values are **not** ground-level measurements. They are never stored as sensor readings, never fill sensor gaps and never calibrate a sensor. Each record keeps the fields in [Data Flow §5](ACSIP_Data_Flow.md). |
| Provider adapter | One adapter holds all provider-specific details, so another provider can replace it without changing modules, tables or screens (Data Flow §5). Open-Meteo is the recommended prototype provider **subject to confirmation of its usage terms and attribution requirements (OD-5)**. |
| Live enablement | Off until the venue coordinates are verified (OD-13) and the provider terms are confirmed (OD-5). Until then the panel says why, and tests use mocked responses. |
| Impact analysis | Transparent rules first (rain expected, drying demand high or low), each showing its inputs |
| Phase | 1 essential: adapter, display and archive. 3: impact analysis |

### 2.5 Prediction Engine
| | |
|---|---|
| Purpose | Estimate near-term pitch condition with stated uncertainty, only where data supports it |
| Owns | `model_versions`, `predictions` |
| Phase | 3: readiness evaluation always; models are shown only when Stages A and B pass |

### 2.6 Computer Vision Engine
| | |
|---|---|
| Purpose | Extract surface measures from photographs |
| Owns | `images`, `vision_results` |
| Phase | 3 (analysis); capture protocol and photo collection from Phase 2 |

### 2.7 Sensor Engine
| | |
|---|---|
| Purpose | Devices, channels, calibration, ingestion, validation, health |
| Inputs | ESP32 and simulator batches, heartbeats |
| Outputs | Validated readings, device status, events |
| Owns | `devices`, `sensor_channels`, `calibrations`, `sensor_readings` |
| Key interfaces | `POST /api/v1/ingest/readings`, `POST /api/v1/ingest/heartbeat`, device and calibration management |
| Rules | Raw value is never overwritten. Uncalibrated moisture is shown as a raw or relative index, never as a water-content percentage. |
| Phase | 1: readings endpoint, validation, simulator. 2: hardware, calibration, heartbeat |

### 2.8 Alert Centre
| | |
|---|---|
| Purpose | Rules, alert lifecycle, notifications |
| Owns | `alert_rules`, `alerts` |
| Rule types | Threshold (with minimum duration and hysteresis), rate of change, device silent, sensor fault, forecast condition, job failure |
| Condition indicators | Phase 1: per channel, `Within range`, `Above threshold`, `Below threshold`, `Stale` or `No data`, from thresholds the admin sets. They describe readings against settings, **not** pitch quality. Demo thresholds are illustrative. |
| Lifecycle | Open → Acknowledged → Resolved, with auto-resolve when the condition clears |
| Noise control | One open alert per rule and target; cooldown |
| Channels | In-app only in the prototype; email or messaging later through an adapter |
| Phase | 1: threshold rules, acknowledge, condition indicators. 2: device health. 3: forecast and prediction rules |

## 3. AI and prediction architecture (I)

No model is trained or validated today. This section defines how one would earn trust.

### 3.1 What is predicted

| Target | Status | Condition |
|---|---|---|
| Surface soil moisture at 24 h and 48 h | **First candidate, conditional** | Readiness evaluation in §3.2 and §3.3 |
| Surface temperature trend | Possible later | Own data and gate |
| Hardness category | Possible later | Regular impact-hammer readings and own gate |
| Crack or grass change | Possible later | Repeatable image series and own gate |
| Ball behaviour or match outcome | **Out of scope** | No suitable data or method in this design |

### Evidence classes

Origin says how a record arrived. **Evidence class** says how far it can be trusted. Both are stored and shown.

| Class | Meaning | May be used for |
|---|---|---|
| `VERIFIED` | Source and method checked and accepted: a documented, calibrated measurement, or a citable record from a party in a position to know | Reference truth, validation, training |
| `EXPERIMENTAL` | A physical measurement by this project, not yet verified | Training if calibrated; never as validation truth |
| `UNVERIFIED` | External or unchecked information: provider weather, press or encyclopaedia reports, unreviewed imports | Provider weather: labelled display and declared model input. Other items: held for review, not presented as venue fact, not used |
| `SIMULATED` | Generator output | Software tests only |

Verified, experimental and simulated are the owner's required distinction; `UNVERIFIED` is a proposed fourth class (OD-12) for outside information. Models, predictions and validation reports list the classes of their inputs.

Promotion to `VERIFIED` is an explicit admin action with a note, never automatic. `SIMULATED` can never be changed. With a single admin this is self-verification, which is a limitation.

### 3.2 Prediction readiness for soil moisture

**None of the four numbers below is scientifically validated.** I know of no study that establishes them for cricket pitch soil. They are **configurable experimental thresholds**: engineering starting points to be revised from field evidence.

| Criterion (default) | Purpose | Basis | How it is computed | What it does not guarantee |
|---|---|---|---|---|
| 20 independent reference samples | Compare estimates with truth the probe and calibration never saw | Provisional target | Count `VERIFIED` samples for this probe's location and soil that were not used in calibration | Adequate precision. With 20 independent, well-behaved errors an RMSE estimate still has roughly 16% relative standard error; clustered samples are worse. |
| 60 days of calibrated history | Provide enough time for fitting and a later held-out period | Provisional target | Days spanned by history covered by a valid calibration | Seasonal coverage. 60 days gives at most about 60 non-overlapping 24 h outcomes and 30 at 48 h. |
| 5 wetting and drying cycles | See the response to water, not only slow drying | Provisional target | Count rises of at least a set size followed by a fall of at least a set size; both sizes configurable and set after calibration | Variety of weather, watering amounts or cover use |
| 80% hourly coverage | Limit bias from missing periods | Provisional target | Hours with at least one quality-passed calibrated reading, divided by hours in the window; the longest gap is reported beside it | Evenly spread gaps. One 12-day gap in 60 days still gives 80%. |

**Design requirements** (needed by the method, not numeric choices):

| Requirement | Purpose |
|---|---|
| Probe calibrated on the same soil, with documented error accepted by the owner | Readings must mean water content. The acceptable error is set after Phase 2 results. |
| Watering, cover and rolling events recorded for the whole window, confirmed by the admin | Explains changes weather cannot |
| Provider forecasts archived as retrieved | Evaluation must use only what was known at the time |
| Physical data from the same venue, strip and probe | Simulated data never counts; test-site data never counts towards Chepauk |

### 3.3 How readiness is evaluated

Two separate stages. Passing the first says only that evaluation is possible.

```mermaid
flowchart LR
  D["Physical history, references, events, forecasts"] --> A{"Stage A: data ready?"}
  C["Versioned threshold settings"] --> A
  A -->|"No"| N["Prediction not available, with reasons"]
  A -->|"Yes"| B{"Stage B: beats baseline on held-out data?"}
  B -->|"No"| N
  B -->|"Yes"| S["Show estimate labelled backtested"]
  S --> F["Compare with later reference samples"]
  F --> V["field_validated, only with evidence"]
```

- **Stage A** runs on demand for a venue, strip and probe. Each criterion reports its current value, threshold and pass or fail. All must pass.
- **Stage B** is an offline evaluation under §3.5. The minimum margin over the baseline is agreed before the evaluation is run.
- Thresholds live in one version-controlled settings file. A change records the old value, new value, reason and date, and is not made merely to turn a failing result into a pass.
- Every prediction stores the threshold version and criterion values in force.
- If Stage A later fails (for example a probe stops reporting), estimates are withdrawn.

#### Model ladder
Each step is adopted only if it beats the one below on held-out data.

| Tier | Method | Purpose |
|---|---|---|
| 0 | Persistence and recent-trend baseline | The bar every model must clear |
| 1 | Physics-informed drying and wetting model (water in from rain and watering, loss driven by weather and cover) | Works with limited data; explainable |
| 2 | Regularised regression or tree ensemble | When enough calibrated history exists |
| 3 | More complex models | Only with evidence; not planned |

### 3.4 Confidence

A single "confidence %" is not used. Each prediction carries:

- **Validation status:** `unvalidated` (registry only, never shown as an estimate), `backtested` or `field_validated`, per model and venue.
- **Range:** from observed errors at that horizon. No range is shown before errors exist.
- **Data sufficiency:** sensor coverage, calibration age, forecast age, missing events.
- **Out-of-experience flag:** inputs outside what the model has seen.
- **Provenance:** the evidence classes of the inputs. User-facing predictions use physical measurements plus declared provider weather; simulated pipeline tests stay outside the dashboard.

### 3.5 Evaluation rules

Time-ordered splits only (no random shuffling); report error by horizon against Tier 0; evaluate using the forecast available at the time, not actual later weather; hold out whole periods or strips. `field_validated` requires comparison with independent reference measurements, not only with the probe. Simulated data may test the pipeline but **never** counts as evidence of accuracy, since a model would only be recovering the simulator's own rules.

## 4. Computer vision architecture (J)

```mermaid
flowchart LR
  C["Capture by protocol"] --> U["Upload with strip and time"]
  U --> Q{"Quality gate: blur, exposure, markers"}
  Q -->|"Fail"| R["Reject with reason"]
  Q -->|"Pass"| N["Perspective rectification and colour reference"]
  N --> A["Grass, texture and crack analysis"]
  A --> G["Per-cell grid in strip coordinates"]
  G --> V["Overlay and human review"]
```

**Capture protocol:** fixed viewpoints or a marked overhead pole position; four reference markers of known position; a colour or grey card; recorded time and lighting notes; no players or equipment in frame.

| Analysis | Initial method | Output | Limitation |
|---|---|---|---|
| Grass coverage | Colour-space segmentation | Green cover fraction per cell | Dry or straw-coloured grass can be read as bare soil. Reported as **green** cover. |
| Surface texture | Local texture statistics | Relative index | Not a physical roughness measurement; sensitive to light and resolution |
| Visible cracks | Edge and ridge filtering plus morphology | Candidate crack mask, length density | Confused by shadows, grass and marks. Smallest detectable width depends on camera resolution and height and must be measured. |
| Condition mapping | Aggregate to the strip grid | Layers for PitchTwin | Only covers what the photo covers |

**Learned models** (segmentation) are a later option, needing an annotated image set with permission to use it, and a held-out evaluation. A public pitch dataset is not assumed to exist.

Results are stored with algorithm version and parameters so images can be reprocessed. The admin (later a curator) can mark a result accepted or rejected; those marks build the future annotation set.

## 5. Digital twin architecture (K)

At this stage PitchTwin is a **data-backed spatial model**, not a physics simulation of the pitch. **2D comes first.** Phase 1 shows only sensor positions and latest values; condition layers arrive in Phase 4; 3D is a later milestone (4B).

### 5.1 Coordinate system
Strip-local metres: `y` along the pitch from the centre of the End A bowling crease (0 to 20.12 m), `x` across it from the centre line (about ±1.52 m). These are [standard dimensions](https://www.icc-cricket.com/news/mens-test-match-clause-6-the-pitch), not a Chepauk survey. The initial view is labelled **"Representative pitch - not a surveyed Chepauk strip"**, with ends named A and B and no assumed orientation. Geometry is configurable per strip. Default grid cell is about 0.25 m.

### 5.2 Layers and honesty

Layers: moisture, temperature, green cover, crack candidates, texture index, manual observations.

| Cell status | Meaning | Display |
|---|---|---|
| Measured | A reading or image covers the cell within the freshness window | Solid |
| Interpolated | Between nearby measurements, within a set radius | Lighter with pattern |
| Unknown | No support | Hatched, no value |

Interpolation uses inverse-distance weighting only when at least three positioned points exist. Nothing is extrapolated.

### 5.3 State flow

```mermaid
flowchart LR
  R["Positioned readings"] --> B["Grid builder at time t"]
  V["Vision grids"] --> B
  O["Observations"] --> B
  B --> ST["Twin state: values, status, age, origin"]
  ST --> D2["2D canvas view"]
  ST -.-> D3["3D view, milestone 4B"]
  PR["Prediction Engine"] --> SC["Scenario state"]
  ST --> SC
  SC --> D2
```

State is computed on request from stored data and cached; a time slider replays history.

### 5.4 2D first, 3D later
- **2D (Phase 4, primary):** top-down strip, layer selector, cell inspection (value, age, source), time slider. It must be complete on its own.
- **3D (milestone 4B):** starts only after the 2D view is accepted and is approved separately. It draws the same twin state, so no backend change is expected. The surface is flat because ACSIP does not measure height. Any raised relief representing a data value is labelled as exaggeration, not shape.

### 5.5 Condition simulation
Available only when a model has passed readiness Stages A and B. "What if" inputs (cover on or off, watering amount, an alternative forecast) are run through the Prediction Engine. Only variables the active model uses are offered. Results are labelled `SCENARIO`, carry the model's validation status and are never written into measured history. Without such a model, the scenario controls are unavailable.
