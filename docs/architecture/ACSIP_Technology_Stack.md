# ACSIP Technology Stack

Version 0.4.1 · Revised draft · 9 December 2026 · Status: **PENDING FINAL APPROVAL**

Exact versions are chosen and pinned at the start of Phase 1.

## 1. Approved technologies (unchanged)

| Layer | Technology | Role |
|---|---|---|
| Frontend | React, TypeScript, Vite | Web application |
| Styling | Tailwind CSS | Design tokens and layout |
| Backend | Python, FastAPI, Pydantic | API and domain logic |
| Data | SQLite, SQLAlchemy | Persistence |
| Hardware | ESP32 | Sensor nodes |
| Testing | Pytest | Backend tests |

No replacement of an approved technology is proposed. For transparency, the companion packages these technologies themselves require are named here: `react-dom`, the Vite plugin for React, Tailwind's Vite integration and the TypeScript type packages for React. Automatically installed transitive packages appear in the lock files. **No other library will be added without project-owner approval.**

## 2. Phase 1 dependency review

**These seven are proposed, not approved.** Each requires project-owner approval (OD-14). If one is declined, the alternative in the last column applies.

### 2.1 Seven proposed dependencies for essential Phase 1 (owner approval required)

| Dependency | Use | Why it is necessary | Without it |
|---|---|---|---|
| Uvicorn | Runtime | FastAPI needs an ASGI server | The API cannot run |
| Alembic | Runtime | Observations logged early are real data that must survive schema changes | Manual SQL or data loss |
| argon2-cffi | Runtime | Safe password storage | Standard-library `scrypt` is a workable zero-dependency alternative, with more hand-written security code |
| React Router | Runtime | Several screens with shareable URLs | Hand-written routing |
| Apache ECharts | Runtime | Interactive time-series charts | Hand-built charts |
| httpx | Runtime and test | Weather requests and the simulator's uploads; required by FastAPI's test client | Standard library for requests; no test client |
| Vitest | Test | Frontend logic tests and static rendering of provenance badges (with `react-dom/server`, no extra DOM library) | Untested UI rules |

### 2.2 Removed from Phase 1

None of these is proposed for Phase 1 approval, and none is installed unless the owner approves it separately.

| Earlier proposal | Decision | Instead | Reconsider when |
|---|---|---|---|
| pydantic-settings | Drop | Environment variables loaded into a Pydantic model | Configuration grows |
| APScheduler | Defer | A small async loop for the weather pull | Several jobs with differing schedules |
| TanStack Query | Defer | Small fetch and polling hooks | Caching and refetch logic gets repetitive |
| openapi-typescript | Defer | Hand-written types | Types drift from the API |
| Testing Library | Optional | Vitest on logic and simple rendering | Interaction tests are needed |
| Ruff, ESLint | Optional, recommended | TypeScript compiler and tests | Any time; low cost |
| mypy, Prettier | Optional | Editor tooling | More contributors |
| GitHub Actions | Optional | Run tests locally | The repository is hosted on GitHub |

### 2.3 Later phases

Listed for planning only. Each needs its own approval when its phase begins.

| Dependency | Phase | Why | Alternative |
|---|---|---|---|
| PlatformIO with Arduino core | 2 | Reproducible firmware builds | ESP-IDF (more control, steeper), Arduino IDE (weak reproducibility) |
| Caddy | 2 | TLS on the site LAN | nginx |
| NumPy, OpenCV (headless), python-multipart | 3 | Image analysis and upload | scikit-image |
| scikit-learn | 3, only if Stage A passes and Tier 2 is justified | Regression and evaluation | statsmodels |
| Playwright | 5 | End-to-end checks | Manual testing |
| three.js with react-three-fiber | Milestone 4B | 3D pitch view | Babylon.js |

`python-multipart` is also needed if optional CSV file upload is built in Phase 1.

## 3. Deliberately not included

| Technology | Reason | Reconsider when |
|---|---|---|
| Microservices, Kubernetes | Operational cost without benefit | Independent scaling is needed |
| Kafka, Redis, Celery | Database job table is enough | Job volume or several servers |
| MQTT broker | HTTP covers a few nodes | Many nodes or weak links |
| Time-series database | Rollups on SQLite suffice at prototype volume | Measured query problems |
| Deep-learning framework | No labelled data | Annotated set exists and classical methods fall short |
| Global state library | URL and simple fetch hooks are enough | Real client-side state grows |
| LLM features | Not required by any module | A defined need is approved |

## 4. Weather provider (open decision OD-5)

| Option | Notes |
|---|---|
| **Open-Meteo (recommended for prototype; adoption depends on confirming its usage terms and attribution, OD-5)** | No key. [Free tier is non-commercial only](https://open-meteo.com/en/terms), limited to under 10,000 calls a day, 5,000 an hour and 600 a minute, with CC BY 4.0 attribution. Commercial use needs a paid plan. |
| OpenWeather or similar | API key; check current terms and limits before choosing |
| National meteorological service | Depends on country and access rules |
| On-site weather station | Best local truth; cost and maintenance. Complements a forecast, does not replace it |

**Chennai context:** requests use the venue coordinates and the Asia/Kolkata timezone. Values are model estimates for a grid cell, not readings from Chepauk; [current conditions are also model-derived](https://open-meteo.com/en/docs). The India Meteorological Department is the natural official reference for later comparison; its programmatic access and terms have not been checked.

**Adoption conditions for Open-Meteo.** Before live use the owner confirms: (1) that the applicable terms, including the non-commercial restriction, cover this project; (2) the attribution wording the provider currently requires, which the weather panel then displays; (3) that the planned request rate is within the stated limits. The terms were read on 8 December 2026 and may change. Until confirmed, only mocked responses are used.

**Substitutability.** The provider sits behind a single adapter (Data Flow §5), so another provider can replace Open-Meteo without redesigning ACSIP.

## 5. Environments

| Environment | Setup | Milestone |
|---|---|---|
| Software Demonstrator | Backend and Vite dev server on one computer, localhost only; simulator; `demo` environment; `field` database kept separately for real records; internet access only for weather, once enabled | M1 |
| Physical IoT Prototype | One computer on the site LAN; built frontend and API behind a TLS reverse proxy; ESP32 nodes; `field` environment | M2 |
| With intelligence | Adds the worker process | Phase 3 |
| Future | Containers, PostgreSQL, object storage | Not scheduled |

Docker is not required.

## 6. Known stack limitations

- SQLite allows one writer at a time.
- In-process scheduling limits the API to one instance.
- Polling shows updates with a short delay; SSE, if added, needs proxy buffering turned off.
- TLS on a private LAN needs a locally trusted certificate on browsers and nodes.
- 3D rendering may be slow on low-end devices; the 2D view stays complete on its own.
