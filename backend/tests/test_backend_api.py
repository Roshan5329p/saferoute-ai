"""Comprehensive automated tests for SafeRoute AI Shared Backend (Phase 3)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import get_database
from backend.app.db.sync_models import sync_ml_models_to_db
from backend.app.main import create_app
from backend.app.routers import roads as roads_router
from backend.app.routers import weather as weather_router
from ml.src.api import get_ml_service


@pytest.fixture()
def test_client(monkeypatch):
    monkeypatch.setenv("ADMIN_BOOTSTRAP_SECRET", "TEST_ADMIN_SECRET_123")
    get_settings.cache_clear()

    mock_client = AsyncMongoMockClient()
    mock_db = mock_client["saferoute_test_db"]

    async def _setup():
        await ensure_indexes(mock_db)
        await sync_ml_models_to_db(mock_db, get_ml_service())
        # Seed 2 test road segments: one well-attributed NH45 segment, one sparse/unknown rural segment
        await mock_db["road_segments"].insert_many(
            [
                {
                    "segment_id": "SEG-NH45-01",
                    "osm_way_id": 1001,
                    "name": "GST Road (NH-45) Tambaram Curve",
                    "highway_class": "trunk",
                    "area_type": "rural",
                    "road_feature": "four_plus_divided",
                    "road_geometry": "sharp_curve",
                    "surface": "asphalt",
                    "width_m": 14.0,
                    "lanes": 4,
                    "lit": False,
                    "is_bridge": False,
                    "maxspeed_kmh": 80,
                    "hgv_allowed": True,
                    "junction_density": 0.5,
                    "road_type_s19": "dual_carriageway",
                    "road_class_s19": "a_road",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[80.1200, 12.9200], [80.1250, 12.9250]],
                    },
                    "midpoint": {"type": "Point", "coordinates": [80.1225, 12.9225]},
                },
                {
                    "segment_id": "SEG-RURAL-SPARSE-99",
                    "osm_way_id": 9009,
                    "name": "Unmapped Village Track",
                    "highway_class": "track",
                    "area_type": None,
                    "road_feature": None,
                    "road_geometry": None,
                    "surface": None,
                    "width_m": None,
                    "lit": None,
                    "is_bridge": True,
                    "hgv_allowed": False,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[80.0100, 12.8100], [80.0120, 12.8120]],
                    },
                    "midpoint": {"type": "Point", "coordinates": [80.0110, 12.8110]},
                },
            ]
        )

    asyncio.run(_setup())

    @asynccontextmanager
    async def _noop_lifespan(_app):
        yield

    app = create_app()
    # Replace lifespan with no-op in unit tests (using mongomock-motor via dependency override)
    app.router.lifespan_context = _noop_lifespan
    app.dependency_overrides[get_database] = lambda: mock_db

    # Stub WeatherService.get_weather cleanly for deterministic offline unit tests
    async def _fake_weather(db: Any, lat: float, lon: float) -> Dict[str, Any]:
        return {
            "status": "ok",
            "cache_hit": False,
            "cell_key": f"{round(lat,2):.2f}:{round(lon,2):.2f}",
            "source": "open-meteo",
            "temperature_c": 27.5,
            "precipitation_mm": 6.2,
            "rain_mm": 6.2,
            "wmo_code": 63,
            "canonical_weather": "heavy_rain",
            "road_surface": "wet",
            "visibility_m": 1800.0,
            "is_day": False,
            "light_condition": "dark_unknown",
            "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    monkeypatch.setattr(roads_router._weather_svc, "get_weather", _fake_weather)
    monkeypatch.setattr(weather_router._weather_service, "get_weather", _fake_weather)

    with TestClient(app) as client:
        yield client, mock_db

    get_settings.cache_clear()


def _register_and_token(client: TestClient, email: str, role_secret: str | None = None):
    payload: Dict[str, Any] = {
        "email": email,
        "password": "StrongPassword123!",
        "full_name": "Test User",
        "default_vehicle_category": "two_wheeler",
    }
    if role_secret:
        payload["admin_secret"] = role_secret
    res = client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201, res.text
    body = res.json()
    return body["access_token"], body["user"]


def test_health_and_ml_mounted(test_client):
    client, _ = test_client
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["ml_primary_model"].startswith("nhai_v1")

    ml_res = client.post(
        "/api/v1/ml/predict",
        json={
            "segment_id": "SEG-NH45-01",
            "vehicle_category": "two_wheeler",
            "area_type": "rural",
            "road_feature": "four_plus_divided",
            "road_geometry": "sharp_curve",
            "weather": "heavy_rain",
        },
    )
    assert ml_res.status_code == 200
    assert ml_res.json()["status"] == "OK"


def test_auth_password_hashing_and_rbac(test_client):
    client, db = test_client
    rider_tok, rider = _register_and_token(client, "rider1@example.com")
    assert rider["role"] == "rider"

    # Ensure password is Argon2id hashed in MongoDB (never plaintext)
    stored = asyncio.run(db["users"].find_one({"email": "rider1@example.com"}))
    assert stored["password_hash"].startswith("$argon2id$")
    assert "StrongPassword123!" not in stored["password_hash"]

    # Login works
    login_res = client.post("/api/v1/auth/login", json={"email": "rider1@example.com", "password": "StrongPassword123!"})
    assert login_res.status_code == 200

    # Rider blocked from admin endpoints (403)
    adm_fail = client.get("/api/v1/admin/reports/queue", headers={"Authorization": f"Bearer {rider_tok}"})
    assert adm_fail.status_code == 403

    # Register admin with bootstrap secret -> allowed (200)
    admin_tok, admin_user = _register_and_token(client, "admin@saferoute.ai", role_secret="TEST_ADMIN_SECRET_123")
    assert admin_user["role"] == "authority_admin"
    adm_ok = client.get("/api/v1/admin/reports/queue", headers={"Authorization": f"Bearer {admin_tok}"})
    assert adm_ok.status_code == 200


def test_vehicles_crud_and_selection(test_client):
    client, _ = test_client
    tok, _ = _register_and_token(client, "veh@example.com")
    hdr = {"Authorization": f"Bearer {tok}"}

    v_list = client.get("/api/v1/vehicles", headers=hdr).json()
    assert v_list["count"] == 1

    created = client.post(
        "/api/v1/vehicles",
        headers=hdr,
        json={"category": "heavy_vehicle", "label": "Tata Truck", "height_m": 4.0, "weight_tons": 16.0},
    )
    assert created.status_code == 201
    vid = created.json()["vehicle_id"]
    assert created.json()["is_active"] is True

    # Delete newly created vehicle
    del_res = client.delete(f"/api/v1/vehicles/{vid}", headers=hdr)
    assert del_res.status_code == 200


def test_segment_profiles_and_unknown_data_handling(test_client):
    client, _ = test_client

    # Well-attributed segment -> OK + ML + contextual wet curve + low lighting
    prof = client.get("/api/v1/roads/segments/SEG-NH45-01/profile?vehicle_category=two_wheeler")
    assert prof.status_code == 200
    body = prof.json()
    assert body["ml_prediction"]["status"] == "OK"
    assert len(body["contextual_assessment"]["adjustments"]) >= 2
    assert "open_meteo_live_weather" in body["evidence_sources"]

    # Sparse/unknown segment -> ML returns UNKNOWN, HGV prohibited triggers HIGH for heavy_vehicle, UNKNOWN for car
    prof_sparse_car = client.get("/api/v1/roads/segments/SEG-RURAL-SPARSE-99/profile?vehicle_category=car")
    assert prof_sparse_car.status_code == 200
    sparse_body = prof_sparse_car.json()
    assert sparse_body["ml_prediction"]["ml_risk_tier"] == "UNKNOWN"
    assert sparse_body["final_risk_tier"] == "UNKNOWN"

    prof_sparse_hgv = client.get("/api/v1/roads/segments/SEG-RURAL-SPARSE-99/profile?vehicle_category=heavy_vehicle")
    assert prof_sparse_hgv.status_code == 200
    assert prof_sparse_hgv.json()["compatibility_status"] == "PROHIBITED"
    assert prof_sparse_hgv.json()["is_vehicle_prohibited"] is True
    assert prof_sparse_hgv.json()["contextual_assessment"]["hgv_prohibited"] is True
    # P0.2: Prohibited constraint stays independent from heuristic risk tier on sparse unknown attributes
    assert prof_sparse_hgv.json()["final_risk_tier"] == "UNKNOWN"


def test_hazard_reporting_duplicate_detection_and_admin_review(test_client):
    client, _ = test_client
    rider_tok, _ = _register_and_token(client, "reporter@example.com")
    admin_tok, _ = _register_and_token(client, "chief@saferoute.ai", role_secret="TEST_ADMIN_SECRET_123")
    r_hdr = {"Authorization": f"Bearer {rider_tok}"}
    a_hdr = {"Authorization": f"Bearer {admin_tok}"}

    # 1. Submit initial report -> pending (unverified)
    rep1 = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={
            "category": "pothole",
            "lat": 12.9225,
            "lon": 80.1225,
            "description": "Deep pothole near Tambaram flyover exit",
            "segment_id": "SEG-NH45-01",
        },
    )
    assert rep1.status_code == 201
    assert rep1.json()["is_duplicate"] is False
    assert rep1.json()["report"]["status"] == "pending"
    assert rep1.json()["report"]["is_verified"] is False
    rid = rep1.json()["report"]["report_id"]

    # 2. Submit same category within ~30m -> detected as duplicate & increments confirmations_count
    rep2 = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={
            "category": "pothole",
            "lat": 12.9227,
            "lon": 80.1226,
            "description": "Same deep crater on left lane",
        },
    )
    assert rep2.status_code == 201
    assert rep2.json()["is_duplicate"] is True
    assert rep2.json()["linked_report_id"] == rid
    assert rep2.json()["report"]["confirmations_count"] == 2

    # 3. Admin verifies the report
    ver = client.patch(
        f"/api/v1/admin/reports/{rid}/review",
        headers=a_hdr,
        json={"action": "verify", "notes": "Confirmed via highway patrol camera"},
    )
    assert ver.status_code == 200
    assert ver.json()["report"]["status"] == "verified"
    assert ver.json()["report"]["is_verified"] is True

    # 4. Admin analytics overview returns live stats + ML model metrics
    ov = client.get("/api/v1/admin/analytics/overview", headers=a_hdr)
    assert ov.status_code == 200
    ov_json = ov.json()
    assert ov_json["reports_summary"]["by_status"]["verified"] == 1
    assert ov_json["data_coverage"]["road_segments_count"] == 2
    assert len(ov_json["ml_models"]) == 2

    # 5. Admin audit logs RBAC check (403 for rider, 200 for admin)
    assert client.get("/api/v1/admin/audit-logs", headers=r_hdr).status_code == 403
    logs_res = client.get("/api/v1/admin/audit-logs", headers=a_hdr)
    assert logs_res.status_code == 200
    assert logs_res.json()["count"] >= 2
    assert any(log["action"] == "ADMIN_REPORT_VERIFY" for log in logs_res.json()["logs"])


def test_navigation_alerts_cooldown_and_privacy(test_client):
    client, _ = test_client
    tok_a, _ = _register_and_token(client, "usera@example.com")
    tok_b, _ = _register_and_token(client, "userb@example.com")
    admin_tok, _ = _register_and_token(client, "adm2@saferoute.ai", role_secret="TEST_ADMIN_SECRET_123")

    # Seed verified pothole near IIT Madras gate
    rep = client.post(
        "/api/v1/reports",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "category": "pothole",
            "lat": 12.9920,
            "lon": 80.2340,
            "description": "Large pothole near main gate",
        },
    ).json()["report"]
    client.patch(
        f"/api/v1/admin/reports/{rep['report_id']}/review",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"action": "verify", "notes": "Verified"},
    )

    # User A starts two-wheeler journey
    start_res = client.post(
        "/api/v1/navigation/journeys/start",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "vehicle_category": "two_wheeler",
            "origin_lat": 12.9905,
            "origin_lon": 80.2330,
            "dest_name": "Kelambakkam",
        },
    )
    assert start_res.status_code == 201
    jid = start_res.json()["journey_id"]

    # Location tick 1 (~180m from pothole) -> triggers alert + voice cue
    loc1 = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"lat": 12.9910, "lon": 80.2335, "speed_kmh": 45.0},
    )
    assert loc1.status_code == 200
    assert loc1.json()["alerts_count"] == 1
    assert "Two-wheelers reduce speed" in loc1.json()["alerts"][0]["spoken_text"]

    # Immediate repeat tick -> suppressed by 90s cooldown
    loc2 = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"lat": 12.9912, "lon": 80.2336, "speed_kmh": 45.0},
    )
    assert loc2.status_code == 200
    assert loc2.json()["alerts_count"] == 0

    # User B must be blocked (403) from User A's journey
    forbidden = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"lat": 12.9912, "lon": 80.2336, "speed_kmh": 30.0},
    )
    assert forbidden.status_code == 403

    # End journey -> returns summary; User B history must be empty
    end_res = client.post(f"/api/v1/navigation/journeys/{jid}/end", headers={"Authorization": f"Bearer {tok_a}"})
    assert end_res.status_code == 200
    assert end_res.json()["alerts_triggered_count"] == 1

    hist_b = client.get("/api/v1/navigation/journeys/history", headers={"Authorization": f"Bearer {tok_b}"})
    assert hist_b.status_code == 200
    assert hist_b.json()["count"] == 0
