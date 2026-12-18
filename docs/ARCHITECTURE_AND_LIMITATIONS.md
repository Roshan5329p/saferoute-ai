# SafeRoute AI — Architecture, Geographic Coverage & Limitations

**Updated:** 2026-12-18  
**Platform Version:** `0.2.0` (`ML_SAFETY_SCORING_ENABLED=False` by default)

---

## 1. System Architecture & Data Flow

```mermaid
flowchart LR
    Mobile["Mobile App (Expo / RN)\nGPS + Voice + SQLite Offline"] -->|HTTPS REST + X-Request-ID| MW
    Web["Desktop Web & Authority Console\n(Next.js + MapLibre GL JS + Recharts)"] -->|HTTPS REST + JWT| MW

    subgraph Backend["FastAPI Shared Backend"]
        MW["Middleware\n1MB Body Limit | Rate Limiter | JSON Logs"] --> Routers["Auth | Vehicles | Maps | Roads | Navigation | Reports | Admin"]
        Routers --> Geo["GeoUtils\n(pyproj WGS84 Geod + UTM 326xx/327xx)"]
        Routers --> Intel["RoadIntelligenceEngine\nHard Restrictions + Context + Hazards"]
        Routers --> Opt["RouteOptimizer\nProjected Matching + Anti-Dilution Heuristic"]
        Routers --> ML["MLInferenceService\nnhai_v1 + stats19_aux_v1\n(Experimental Advisory Gate)"]
        Routers --> Tx["Atomic Workflows\n(Mongo Session / Compensating Rollback)"]
    end

    Tx --> DB[("MongoDB + 2dsphere Indexes\nusers, vehicles, road_segments,\nhazard_reports, verification_records,\nactive_journeys, audit_logs")]
    Routers --> Ext["External Providers\n(Semaphore + Bounded Retries + Cache)\nOSRM / ORS | Open-Meteo | Photon / Nominatim"]
```

### Shared Backend Guarantees
- **Single Source of Truth:** Mobile and Web apps invoke the exact same FastAPI REST endpoints; prediction, map-matching, and hazard escalation logic live only on the backend.
- **Privacy & RBAC Separation (`backend/app/schemas.py`, `backend/app/routers/reports.py`):**
  - Public endpoints return allowlisted `PublicHazardSummary` records (coordinates rounded to 4 decimal places / ~11 m; no `user_id`, description, `image_url`, or reporter emails).
  - `/reports/my` requires authentication and ownership filtering; admin queues/decisions require `authority_admin` role.
  - Public route GETs strip owner `user_id`.

---

## 2. Geographic Coverage & Coordinate Reference Systems (`P1.1`, `P3.1`)

### Pre-Ingested OSM Tamil Nadu Corridors
Generated `2026-12-18` from OpenStreetMap API v0.6 (`data/processed/osm_manifest.json`, `7,889` segments split to `<= 500 m` across allowed drivable highway classes):

| Corridor | OSM Ways | Split Segments | Sharp Curves | Bridges | `maxspeed` Tagged | `surface` Tagged |
|---|---:|---:|---:|---:|---:|---:|
| `Chennai_OMR_ECR_Kelambakkam` | 1,301 | 1,741 | 357 | 122 | 223 (`12.8%`) | 749 (`43.0%`) |
| `NH45_Tambaram_Chengalpattu` | 869 | 1,656 | 529 | 131 | 183 (`11.1%`) | 559 (`33.8%`) |
| `NH544_Chengapally_Walayar` | 2,588 | 4,492 | 2,065 | 268 | 565 (`12.6%`) | 1,065 (`23.7%`) |
| **Total Coverage** | **4,758** | **7,889** | **2,951** | **521** | **971 (`12.3%`)** | **2,373 (`30.1%`)** |

### Out-of-Coverage Fallback Behaviour
- Segments outside these corridors, or routes with low coverage (`coverage_pct < ROUTE_MIN_COVERAGE_PCT` = `35.0%`), are explicitly flagged as `LOW_COVERAGE` / `UNKNOWN` (`partial_coverage_warning`).
- SafeRoute AI **never** defaults missing coverage or missing attributes to `LOW RISK`, and **never** implies equal road-segment intelligence outside ingested corridors.

### Projected CRS & Geodesic Distance Rules
- **No planar degree math:** Degree-based distances (`0.0011`, raw `.distance()` on lon/lat) were removed across the backend.
- **Chosen CRS (`backend/app/services/geo_utils.py`):**
  - Point-to-point earth distances and bearings use **WGS84 Ellipsoid (`pyproj.Geod(ellps="WGS84")`)**.
  - Corridor slicing and point-to-polyline orthogonal projections dynamically transform `(lon, lat)` to the **local UTM zone (`EPSG:326xx` North / `EPSG:327xx` South)** computed at the geometry centroid (`valid range: 80°S to 84°N`).

---

## 3. Safety Semantics, Route Scoring & Data States (`P0.2`, `P1.2`, `P1.3`, `P3.2`)

1. **Hard Constraints Before Scoring:**
   - Access restrictions (`closed`, `private`, `no`), vehicle prohibitions (`motorway` two-wheelers, `hgv=no`, `maxheight`, `maxweight`, `width_m`, bridges `< 5.5 m`), and unsupported vehicle classes produce `compatibility_status = "PROHIBITED"`.
   - Prohibited routes are rejected whenever any compliant alternative exists; if all routes violate constraints, the backend returns `NO_COMPLIANT_ROUTE` instead of recommending a prohibited path.
2. **Relative Heuristic Route Risk Score (NOT Crash Probability):**
   - Route ranking applies a heuristic composite index combining:
     - `ROUTE_WEIGHT_AVG` (`0.55`) × length-weighted average score of matched non-unknown segments
     - `ROUTE_WEIGHT_MAX` (`0.30`) × maximum single-segment score
     - `ROUTE_WEIGHT_HIGH_COUNT` (`18.0`) × high-risk segment exposure count factor
     - `ROUTE_WEIGHT_HIGH_FRAC` (`25.0`) × high-risk distance fraction factor
   - Results always include `score_breakdown`, `coverage_pct`, and a `baseline_comparison` against the shortest compliant alternative.
   - UI/API copy qualifies recommendations as **"lower estimated risk among available compliant routes"** rather than claiming a route is "safe".
3. **Explicit `data_state` Distinctions:**
   - Known assessments (`ASSESSED_LOW`, `ASSESSED_MEDIUM`, `ASSESSED_HIGH`), legal prohibitions (`PROHIBITED`), `UNKNOWN / INSUFFICIENT DATA`, `STALE`, `INCOMPLETE_FEATURES`, `PROVIDER_UNAVAILABLE`, and `OOD` are returned and rendered distinctly.

---

## 4. Runtime Versions, Dependencies & Observability (`P2.5–P2.7`)

- **Verified Supported Runtimes:**
  - Python `3.12` (tested on `3.12.14`) with `requirements-lock.txt` (`ml/.venv`)
  - Node.js `20+` / `24.19.0` for `apps/web` (Next.js `16.5.3`, TypeScript) and `apps/mobile` (Expo SDK `54` / React Native `0.81`)
  - MongoDB Atlas or local MongoDB (replica set for ACID multi-document transactions; standalone / `mongomock-motor` uses explicit compensating rollbacks)
- **Health vs. Readiness:**
  - `GET /health`: Lightweight liveness probe reporting application status and runtime version without external provider coupling.
  - `GET /ready`: Readiness check verifying MongoDB connectivity and separating third-party provider telemetry (Open-Meteo, OSRM/ORS, Photon/Nominatim).
- **Structured Logging & Correlation:**
  - `backend/app/middleware.py` attaches `X-Request-ID` to every response, enforces `MAX_REQUEST_BODY_BYTES` (`1 MB`, HTTP `413`), and applies sliding-window per-endpoint rate limiting (HTTP `429`).
  - `backend/app/observability.py` outputs structured JSON logs with JWT Bearer token redaction, tracking route latency, ML latency, DB latency, and external provider failure counts without logging raw user credentials or personal descriptions.
- **Alert Thresholds & Operational Runbook Notes:**
  - Trigger investigation if external provider failures exceed `5` consecutive errors per `5`-minute window (Open-Meteo/OSRM/Photon fallbacks engage automatically and mark segments/routes accordingly).
  - Never set `ML_SAFETY_SCORING_ENABLED=true` in production unless retrained Indian data passes spatial/temporal calibration and fatal-recall thresholds (`docs/ML_MODEL_CARD.md`).

---

## 5. Offline Capabilities Matrix & Physical Android Test Protocol (`P1.6`, `P1.7`)

### Verified Offline Capabilities (Code & Simulated Unit Tests)
| Capability | Works Offline? | Exact Behaviour & Limitations |
|---|---|---|
| **Cached Route Display** | Partial (cached only) | Displays previously fetched route & summary stored in SQLite; new destinations require online routing |
| **Cached Segment / Hazard Display** | Yes (with TTL) | Shows cached segment & hazard snapshots labelled with `lastUpdated` and stale warnings (`STALE` banner when expired) |
| **Map Tiles** | Partial (OS cache only) | MapLibre GL JS tiles only render if previously cached; blank/limited tiles otherwise |
| **Queued Hazard Reporting** | Yes (queued) | Stores report + deterministic `client_report_id` in SQLite; idempotently flushes when online (`4xx` conflicts marked failed instead of infinite retry) |
| **Full Offline Turn-by-Turn Routing** | **No** | Not claimed; requires live OSRM/ORS backend calls for new route computation |

### Physical Android Device Hardware Protocol (NOT YET EXECUTED)
Automated TypeScript checks (`npx tsc --noEmit`) and Node unit tests (`npm test`) verified navigation health states, adaptive GPS intervals, SQLite TTL checks, and idempotent queue sync logic in isolation, **not** on physical Android hardware. Before claiming field readiness on Android, execute the following on an EAS preview APK installed on a physical Android device:
1. Background GPS tracking across screen lock, battery-saver mode, and 15+ minutes of continuous movement (verify `expo-task-manager` adaptive intervals and foreground service notification).
2. Runtime permission revocation (`ACCESS_FINE_LOCATION` and `ACCESS_BACKGROUND_LOCATION`) during active navigation (verify degraded UI banner and diagnostic event persistence).
3. Airplane mode toggle mid-route: verify stale cache labelling, queued hazard creation with `client_report_id`, app kill/restart recovery, and single-record idempotent sync upon reconnect.
4. Audio focus & TTS alert timing with `expo-speech` while moving through real road curves and parallel service roads.

---

## 6. Known Limitations & Troubleshooting

- **Missing OSM Speed/Surface Coverage:** Only `12.3%` (`971/7,889`) of pre-ingested corridor segments carry explicit OSM `maxspeed` tags. SafeRoute AI never fabricates legal speed limits; qualitative caution advisories are shown instead.
- **No Native HGV Turn Restrictions without ORS Key:** Without `ORS_API_KEY`, OSRM car routing is filtered post-hoc using ingested OSM truck/width/bridge tags (`road_intelligence.py`), so corridors outside `osm_manifest.json` lack granular HGV height/weight metadata.
- **Windows `mypy` / `ruff` / Test Runbook:** Use `ml\.venv\Scripts\python.exe`, `ruff.exe`, and `mypy.exe` directly from the repository root; in PowerShell 5.1, chain commands with `;` and invoke `npm.cmd` / `npx.cmd` in `apps/web` and `apps/mobile`.
