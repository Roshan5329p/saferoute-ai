# SafeRoute AI — Hackathon Demo Runbook & Deployment Guide

## 1. Live 5-Minute Judge Demonstration Flow

1. **Product Vision & Editorial Landing (`/`)**
   - Highlight the Deep Teal (`#102F36`) + Electric Lime (`#E6FF58`) automotive-tech identity and contrast with conventional traffic apps: SafeRoute AI scores *road safety intelligence* rather than traffic ETA alone.
2. **Multi-Vehicle Route Comparison (`/dashboard`)**
   - Select **Chennai IIT Madras → Kelambakkam (OMR/ECR)** or **Tambaram → Chengalpattu (NH-45)**.
   - Switch between **Two-Wheeler**, **Car**, and **Heavy Vehicle**:
     - Show Recharts stacked exposure chart (`Low / Medium / High / Unknown` meters).
     - Show **Anti-Dilution Scoring**: a short dangerous curve/bridge visibly elevates route risk instead of hiding inside a 20 km average.
     - Show **Heavy Vehicle Compatibility**: routes crossing `hgv_allowed=False` or narrow bridges are flagged `PROHIBITED / UNSUITABLE` and never recommended.
3. **Explainable Segment Safety Profile (Click any Segment on Map)**
   - Point out the strict separation of:
     - **ML Severity (`nhai_v1.0.0`)** + live **SHAP explanations**
     - **UK STATS19 Auxiliary Speed Benchmark (`stats19_aux_v1.0.0`)** clearly marked cross-domain
     - **Deterministic OSM Geometry + Live Open-Meteo Weather Rules**
     - **Qualitative Speed Advisory** (zero invented legal speed limits)
     - **`UNKNOWN` Honesty** on sparse segments
4. **Community Reporting & RBAC Authority Console (`/reports/new` → `/admin`)**
   - Submit a hazard report (note the *"safely stopped"* safety prompt and 75m duplicate detection).
   - Sign in as `authority_admin` and open `/admin`:
     - Verify the report in the queue (writes immutable `verification_records` & `audit_logs`).
     - Inspect Geographic Hotspots map, Freshness Buckets, and live ML Confusion Matrices + SHAP charts.
5. **Mobile Navigation & Offline Resilience (`apps/mobile`)**
   - Show the Android app hitting the exact same FastAPI backend (`/api/v1/*`), voice alerts via `expo-speech`, and SQLite offline caching + queued hazard reporting.

---

## 2. Cloud Deployment Checklist
- **Database:** MongoDB Atlas M0/M10 cluster (`MONGODB_URI`) with `backend.scripts.verify_mongo_connection` + `backend.scripts.seed_road_segments`.
- **Backend:** Deploy FastAPI (`uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`) on Render / Railway / Cloud Run with `MONGODB_URI`, `JWT_SECRET_KEY`, `ADMIN_BOOTSTRAP_SECRET`, `ALLOWED_ORIGINS`, and optional `ORS_API_KEY`.
- **Web App:** Deploy `apps/web` on Vercel with `NEXT_PUBLIC_API_URL` pointing to the FastAPI URL.
- **Mobile App:** Build Android `.apk` via `npx.cmd eas build --platform android --profile preview` with `EXPO_PUBLIC_API_URL` set to the public FastAPI URL.
