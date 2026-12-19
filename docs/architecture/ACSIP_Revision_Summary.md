# ACSIP Revision Summary

Version 0.4.1 · 9 December 2026 · Status: **PENDING FINAL APPROVAL**

No application code has been written and no implementation has started. This document replaces all earlier revision summaries. Superseded versions are not described here.

Documents covered: [System Architecture](ACSIP_System_Architecture.md) · [Module Architecture](ACSIP_Module_Architecture.md) · [Data Flow](ACSIP_Data_Flow.md) · [Technology Stack](ACSIP_Technology_Stack.md) · [Development Roadmap](ACSIP_Development_Roadmap.md) · [Folder Structure](ACSIP_Project_Folder_Structure.md)

## Part A. v0.3 to v0.4

### A1. Prediction readiness thresholds and validation stages (Module Architecture §3.2, §3.3)

| Change | Why |
|---|---|
| The four defaults (20 independent reference samples, 60 days of calibrated history, 5 wetting and drying cycles, 80% hourly coverage) are marked as configurable experimental thresholds, not scientifically validated requirements | No supporting source was found for any of them |
| Each criterion has a stated purpose, basis, computation and limitation | Makes them reviewable |
| Numeric thresholds are separated from methodological requirements (calibration on the same soil, event logs, archived forecasts, same venue, strip and probe) | They are different kinds of rule |
| Evaluation split into Stage A (data ready) and Stage B (beats the baseline on held-out data) | Enough data does not make a model useful |
| An estimate is shown only after both stages pass; `unvalidated` is a registry status only | The earlier display rule was unclear |
| Thresholds live in one versioned settings file; each prediction stores the version and values in force | Traceability |

### A2. Chepauk and Experimental Test Site separation (System §0, Module §2.1, Data Flow §1 and §7)

| Change | Why |
|---|---|
| Side-by-side definition of the two; the test site is used only if Chepauk access is unavailable | Owner instruction |
| `venue_id` fixed on measurement records; devices and calibrations bound to one venue for life | Moving hardware could otherwise relabel history |
| Authorisation reference required for physical measurements at a stadium | Enforces "authorised measurements only" |
| Test-site screens carry the banner `EXPERIMENTAL TEST SITE: <name> - not Chepauk` | Keeps the real collection location visible |
| Chepauk coordinates and operator, taken from Wikipedia, shown as "pending verification", not as facts; unverified history held for review | The earlier version displayed unverified information |

### A3. Weather data provenance (Data Flow §5, Module §2.4)

| Change | Why |
|---|---|
| New `weather_fetches` table; records keep provider, requested and grid location, classification, valid time, retrieval time and units | The required fields; failed pulls also need a home |
| Classifications `FORECAST`, `CURRENT_ESTIMATE`, `OBSERVATION` | The provider's "current" values are model output, not station readings |
| No forecast issue time is assumed; retrieval time is recorded | The provider's documentation shows none |
| Weather appears in a separate panel badged `EXTERNAL`; a badge and style table covers every data category | Visible distinction from sensor readings |

### A4. Security and confidentiality (System §8)

| Change | Why |
|---|---|
| Removed the earlier statement that Chepauk pitch information should be treated as restricted | No evidence supports it |
| Three sensitivity levels, `public`, `internal`, `confidential`, with a `sensitivity` field | Separates public, experimental and venue-provided information |
| Phase 1 access controls listed: admin login, venue checks, size and rate limits, localhost binding, safe error responses | Basic secure practice |
| The ICC Anti-Corruption Code's bearing on ACSIP is stated as not established | No invented legal requirement |

### A5. Phase 1 milestone breakdown (Development Roadmap)

| Change | Why |
|---|---|
| The twelve earlier deliverables are replaced by nine milestones, P1.1 to P1.9, in the owner's order, each with objective, modules, output, dependencies, testing procedure and completion criteria | Smaller, testable steps |
| "Basic rule-based condition indicators" means readings compared with admin-set thresholds, owned by Alert Centre | Avoids implying a pitch-quality rating (needs confirmation, OD-15) |
| No milestone needs hardware or ground access | Phase 1 must not depend on them |

### A6. Cross-document consistency (fixed after an independent review)

| Change | Why |
|---|---|
| A field database was added to Phase 1 so real records have a home | Real manual records had no safe database |
| Verification fields and a verification command added (P1.3) | Weather depended on a verification that could not be recorded |
| Provenance columns completed on the remaining tables | Schema must match the principle that every value carries venue, origin and evidence class |
| Remaining single-"gate" wording and the pipeline diagram updated to Stages A and B | Contradiction |
| Event bus, combined timeline and test setup placed in the roadmap | Gaps |
| Vision folders renamed to `computer_vision_engine` and `computer-vision-engine`; GitHub Actions listed as optional | Naming and technology consistency |

## Part B. v0.4 to v0.4.1

Corrections requested at owner review. The architecture is unchanged and no feature is added.

| # | Request | What changed | Where |
|---|---|---|---|
| 1 | Replace the outdated summary | This document, covering v0.3 to v0.4 and these corrections, with open decisions | This file |
| 2 | Open-Meteo conditional; adapter kept | Adoption is stated as dependent on confirming the usage terms and attribution requirements (OD-5). Three adoption conditions listed. The single provider adapter is described as the way to substitute another provider with no change to tables, screens or modules | Stack §4, Data Flow §5, Module §2.4, System §12 |
| 3 | Dependencies are proposals | The seven (Uvicorn, Alembic, argon2-cffi, React Router, Apache ECharts, httpx, Vitest) are labelled proposed, not approved (OD-14). The companion packages the approved technologies require are named, and no other library may be added without approval | Stack §1, §2 |
| 4 | Chepauk verification | Coordinates and operator stay pending. **Live weather is disabled until coordinates are verified** and provider terms are confirmed; if not met by P1.9, M1 is accepted with weather "not enabled". Standard pitch dimensions are labelled as a standard and kept apart from any Chepauk survey, which would need a real survey and authorisation | Module §2.1, §2.4, Data Flow §5, Roadmap P1.7, System §0 |
| 5 | Database environments | New Data Flow §1.1: explicit environment selection with no default; separate paths with refusal of mismatched or symbolic-link paths; independent per-environment backup and restore; demo-only reset that never opens the field location; visible environment badge; tests T1 to T7 on temporary directories | Data Flow §1.1, System §3 and §8, Roadmap P1.1 to P1.3 and P1.9, Folders |
| 6 | Final consistency check | Version number, module names, technology list, evidence classes, venue rules, Phase 1 scope and links checked across all seven documents by script and by reading | All |

**Details I chose that you did not specify** (all in Data Flow §1.1, for review): the variable name `ACSIP_ENV`, the `data/<environment>/` directory layout, the typed confirmation on reset, the safety backup before a field restore, and separate admin accounts per environment. A third environment, `test`, is used for automated tests so they never touch `data/`.

## Open decisions

Decisions marked **Required** can only be made by the project owner. The others are approved together with the architecture or are needed later.

| ID | Decision | Status |
|---|---|---|
| OD-5 | Confirm Open-Meteo's usage terms and attribution apply to this project | **Required** (blocks live weather) |
| OD-8 | Who may see pitch data around matches | **Required** |
| OD-10 | Accept the four readiness thresholds as experimental settings | **Required** |
| OD-12 | Approve `UNVERIFIED` as a fourth evidence class | **Required** |
| OD-13 | Source that verifies Chepauk coordinates and operator | **Required** (blocks live weather) |
| OD-14 | Approve the seven Phase 1 dependencies | **Required** |
| OD-15 | Confirm what "condition indicators" mean | **Required** |
| OD-1, OD-2 | Chepauk access; reference equipment | Owner to confirm |
| OD-9 | Deadline, team size, hardware budget | Owner to provide |
| OD-3, OD-4, OD-7 | Local deployment; HTTP for devices; first prediction target | With architecture |
| OD-6, OD-11 | Firmware framework; test-site name and location | Before Phase 2 |

Full wording and recommendations are in [System Architecture §12](ACSIP_System_Architecture.md).

## Status

**PENDING FINAL APPROVAL.** Implementation starts only after the project owner approves.
