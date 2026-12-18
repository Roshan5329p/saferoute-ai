# SafeRoute AI

**Predict the Risk. Navigate Safer. Protect Every Journey.**  
*IIT Madras Road Safety Hackathon — Theme: Safer Speeds on Rural Roads and Highways*

SafeRoute AI is a multi-vehicle, risk-aware navigation and road-safety intelligence ecosystem consisting of a **shared FastAPI + MongoDB + ML backend**, an **Android-first React Native (Expo) mobile app**, and a **Next.js desktop web platform & RBAC Authority Console**.

---

## Architecture Overview

- **Shared Backend (`backend/`):** Python FastAPI, Motor async MongoDB (`2dsphere` GeoJSON indexes), Argon2id + JWT auth, RBAC, Open-Meteo live weather (15-min spatial cache), Photon/Nominatim geocoding, OpenRouteService/OSRM routing, central `RoadIntelligenceEngine`, and anti-dilution `RouteOptimizer`.
- **Reproducible ML Engine (`ml/`):**
  - **Primary India-Native Model (`nhai_v1.0.0`):** Trained on deduplicated NHAI Selected Indian Highways crash records (Zenodo DOI `10.5281/zenodo.16946653`, `8,116` raw rows → `4,052` unique crashes) with temporal holdout (`2013–2018` train, `2022–2023` test) and SHAP explainability.
  - **Auxiliary Cross-Domain Benchmark (`stats19_aux_v1.0.0`):** Trained on UK DfT STATS19 (`2023` train `119,434`, `2024` test `115,155`) to quantify speed-limit × rural × lighting × vehicle-class severity effects; strictly isolated and tagged as cross-domain evidence.
  - Full details and honest metrics: [ML_MODEL_CARD.md](docs/ML_MODEL_CARD.md).
- **Pre-Ingested Tamil Nadu OSM Corridors (`data/`):** `7,889` road segments (`<= 500m`) across Chennai OMR/ECR, NH-45 (Tambaram–Chengalpattu), and NH-544 (Chengapally–Walayar) with computed curvature, turning radius, junction density, bridge flags, and honest missing-tag tracking (`osm_manifest.json`).
- **Mobile App (`apps/mobile/`):** Expo Router + TypeScript, MapLibre GL JS WebView, foreground/background GPS (`expo-task-manager`), `expo-speech` voice warnings, `expo-notifications`, and `expo-sqlite` offline route/segment/hazard cache + queued hazard reporting.
- **Desktop Web & Authority Console (`apps/web/`):** Next.js App Router, Tailwind CSS, MapLibre GL JS, Recharts, split-pane Route Planner & Comparison, slide-over Segment Safety Profile inspector, and RBAC-protected `/admin` console.

---

## Quick Start

### 1. Configure Environment & Seed Road Segments
```powershell
copy backend\.env.example backend\.env
# Set MONGODB_URI, JWT_SECRET_KEY, ADMIN_BOOTSTRAP_SECRET (and optional ORS_API_KEY) in backend\.env

ml\.venv\Scripts\python.exe -m backend.scripts.verify_mongo_connection
ml\.venv\Scripts\python.exe -m backend.scripts.seed_road_segments
```

### 2. Run Shared FastAPI Backend
```powershell
ml\.venv\Scripts\uvicorn.exe backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Run Desktop Web & Authority Dashboard (`apps/web`)
```powershell
copy apps\web\.env.example apps\web\.env.local
cd apps\web
npm.cmd run dev
```
Open `http://localhost:3000` (Route Planner: `/dashboard`, Authority Console: `/admin`).

### 4. Run Mobile App (`apps/mobile`)
```powershell
cd apps\mobile
npx.cmd expo start
```
For physical Android device verification of background GPS & notifications, build an installable APK with EAS (`apps/mobile/README.md`).

---

## Verification Commands
```powershell
# All ML, Backend, Road Intelligence, RBAC, and 10-Step E2E Tests
ml\.venv\Scripts\python.exe -m pytest backend\tests\ ml\tests\ -v

# Mobile TypeScript check
cd apps\mobile; npx.cmd tsc --noEmit

# Web Production Build
cd apps\web; npm.cmd run build
```

---

## Responsible AI & Honest Limitations
- **Severity ≠ Future Accident Probability:** The ML models estimate conditional crash severity given collision context (open crash logs lack AADT traffic exposure denominators).
- **Unknown Data Never Defaults to Low Risk:** Road segments missing core attributes return `UNKNOWN / INSUFFICIENT DATA`.
- **No Invented Speed Limits:** Only explicit OSM `maxspeed` tags are shown as references; qualitative safety advice is provided otherwise.
- **Unverified Reports Stay Unverified:** Community hazard reports remain labelled *Pending / Unverified* until reviewed in the RBAC Authority Console.
- **Real-Device Hardware Note:** Physical Android device verification (background GPS task, notifications, and offline field testing) should be performed using the EAS preview APK build.
