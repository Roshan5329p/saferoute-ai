# SafeRoute AI

**Predict the Risk. Navigate Safer. Protect Every Journey.**  
*IIT Madras Road Safety Hackathon — Theme: Safer Speeds on Rural Roads and Highways*

SafeRoute AI is a multi-vehicle, risk-aware navigation and road-safety decision-support platform consisting of a **shared FastAPI + MongoDB + ML backend**, an **Android-first React Native (Expo) mobile app**, and a **Next.js desktop web platform & RBAC Authority Console**.

---

## Architecture Overview

- **Shared Backend (`backend/`):** Python 3.12 FastAPI, Motor async MongoDB (`2dsphere` GeoJSON indexes + replica-set session / compensating transactions), Argon2id + JWT auth, allowlisted RBAC schemas, Open-Meteo live weather (15-min spatial cache), Photon/Nominatim geocoding, OpenRouteService/OSRM routing, WGS84/UTM projected geometry helpers (`pyproj`), central `RoadIntelligenceEngine`, and anti-dilution `RouteOptimizer`.
- **Reproducible ML Engine (`ml/`):**
  - **Primary India-Native Model (`nhai_v1.0.0`):** Trained on deduplicated NHAI Selected Indian Highways crash records (Zenodo DOI `10.5281/zenodo.16946653`, `8,116` raw rows → `4,052` unique crashes) with temporal (`2013–2018` train, `2022–2023` test) & spatial block holdouts, Brier/ECE calibration metrics, dummy baselines, OOD flags, and SHAP explainability.
  - **Safety Gate:** `ML_SAFETY_SCORING_ENABLED=False` by default because `nhai_v1.0.0` temporal macro F1 (`0.2737`) is below the stratified baseline (`0.3147`) and misses `79.22%` of fatal crashes; ML outputs remain visible as experimental advisory metadata while deterministic rules, restrictions, weather, and verified reports drive safety decisions.
  - **Auxiliary Cross-Domain Benchmark (`stats19_aux_v1.0.0`):** Trained on UK DfT STATS19 (`2023` train `119,434`, `2024` test `115,155`); strictly isolated and tagged as cross-domain evidence.
  - Full details, reproduced metrics, and documentation: [ML Model Card](docs/ML_MODEL_CARD.md) and [Architecture & Limitations](docs/ARCHITECTURE_AND_LIMITATIONS.md).
- **Pre-Ingested Tamil Nadu OSM Corridors (`data/`):** `7,889` road segments (`<= 500m`) across Chennai OMR/ECR (`1,741`), NH-45 Tambaram–Chengalpattu (`1,656`), and NH-544 Chengapally–Walayar (`4,492`) with curvature, turning radius, junction density, bridge/restriction flags, and explicit missing-tag tracking (`data/processed/osm_manifest.json`).
- **Mobile App (`apps/mobile/`):** Expo Router + TypeScript, MapLibre GL JS WebView, adaptive foreground/background GPS (`expo-task-manager`), `expo-speech` voice warnings, `expo-notifications`, explicit `demoMode` location guardrails, and `expo-sqlite` offline route/segment/hazard cache with idempotent queued report sync.
- **Desktop Web & Authority Console (`apps/web/`):** Next.js 16 App Router, Tailwind CSS, MapLibre GL JS, Recharts, split-pane Route Planner & Comparison, slide-over Segment Safety Profile inspector, and paginated RBAC-protected `/admin` console.

---

## Reproducible Setup & Quick Start

### 1. Install Dependencies
```powershell
# Backend & ML (Python 3.12 pinned constraints)
python -m venv ml\.venv
ml\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt

# Desktop Web (Node 20+ / 24+)
Set-Location apps\web; npm.cmd ci

# Mobile App
Set-Location ..\mobile; npm.cmd ci
```

### 2. Configure Environment & Seed Road Segments
```powershell
copy backend\.env.example backend\.env
# Set MONGODB_URI, JWT_SECRET_KEY, ADMIN_BOOTSTRAP_SECRET (and optional ORS_API_KEY) in backend\.env

ml\.venv\Scripts\python.exe -m backend.scripts.verify_mongo_connection
ml\.venv\Scripts\python.exe -m backend.scripts.seed_road_segments
```

### 3. Run Shared FastAPI Backend
```powershell
ml\.venv\Scripts\uvicorn.exe backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 4. Run Desktop Web & Authority Dashboard (`apps/web`)
```powershell
copy apps\web\.env.example apps\web\.env.local
Set-Location apps\web
npm.cmd run dev
```
Open `http://localhost:3000` (Route Planner: `/dashboard`, Authority Console: `/admin`).

### 5. Run Mobile App (`apps/mobile`)
```powershell
Set-Location apps\mobile
npx.cmd expo start
```
For physical Android device verification of background GPS, permission revocation, and airplane-mode sync, build an installable APK with EAS (`apps/mobile/README.md`) and follow [Architecture & Limitations](docs/ARCHITECTURE_AND_LIMITATIONS.md#5-offline-capabilities-matrix--physical-android-test-protocol-p16-p17).

---

## Automated Verification & CI Gates

Automated GitHub Actions workflows live in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Run all local checks from the repository root (PowerShell 5.1):

```powershell
# Backend + ML lint, static types, and full pytest suite (26 tests)
ml\.venv\Scripts\ruff.exe check backend ml
ml\.venv\Scripts\mypy.exe backend/app ml/src
ml\.venv\Scripts\python.exe -m pytest backend\tests\ ml\tests\ -v

# Desktop Web lint, TypeScript check, and production build
Set-Location apps\web; npm.cmd run lint; npx.cmd tsc --noEmit; npm.cmd run build

# Mobile TypeScript check & offline/navigation unit tests
Set-Location apps\mobile; npx.cmd tsc --noEmit; npm.cmd test
```

---

## Responsible AI & Honest Product Claims

- **Decision Support, Not a Safety Guarantee:** Routes are ranked by a transparent relative risk heuristic alongside shortest-compliant comparisons (`lower estimated risk among available compliant routes`), never promising a "100% safe route".
- **Severity ≠ Future Accident Probability:** The ML models estimate conditional crash severity given collision context (open crash logs lack AADT exposure denominators) and are gated off from autonomous route scoring by `ML_SAFETY_SCORING_ENABLED=False`.
- **Hard Vehicle Restrictions Separated from Scores:** `PROHIBITED` segments and `NO_COMPLIANT_ROUTE` states are enforced before weighted ranking.
- **Explicit Coverage, Freshness & Unknown States:** Road segments outside pre-ingested Tamil Nadu corridors or missing core attributes explicitly surface `UNKNOWN / INSUFFICIENT DATA` or `LOW_COVERAGE` — never defaulting to `LOW RISK`.
- **No Invented Speed Limits:** Only explicit OSM `maxspeed` tags are shown as references; qualitative safety advisories are used otherwise.
- **Physical Android Validation Pending:** Mobile offline storage, TTL rules, adaptive GPS logic, and idempotent report sync have unit-test coverage on Node.js, **not** physical Android field-test sign-off.
