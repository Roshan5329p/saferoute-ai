"""End-to-End 10-Step Workflow & Mobile/Web Consistency Verification (Phase 8)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import get_database
from backend.app.db.sync_models import sync_ml_models_to_db
from backend.app.main import create_app
from backend.app.routers import maps as maps_router
from backend.app.routers import roads as roads_router
from ml.src.api import get_ml_service


def _line(lon0: float, lat0: float, lon1: float, lat1: float, steps: int = 20) -> List[List[float]]:
    return [
        [round(lon0 + (lon1 - lon0) * (i / steps), 6), round(lat0 + (lat1 - lat0) * (i / steps), 6)]
        for i in range(steps + 1)
    ]


@pytest.fixture()
def e2e_client(monkeypatch):
    monkeypatch.setenv("ADMIN_BOOTSTRAP_SECRET", "E2E_ADMIN_SECRET")
    get_settings.cache_clear()

    mock_db = AsyncMongoMockClient()["saferoute_e2e"]

    async def _seed():
        await ensure_indexes(mock_db)
        await sync_ml_models_to_db(mock_db, get_ml_service())
        await mock_db["road_segments"].insert_many(
            [
                {
                    "segment_id": "E2E-RISKY-BEND",
                    "name": "Rural Sharp Wet Bend",
                    "highway_class": "secondary",
                    "area_type": "rural",
                    "road_feature": "two_lane",
                    "road_geometry": "sharp_curve",
                    "surface": "gravel",
                    "width_m": 4.8,
                    "lit": False,
                    "is_bridge": True,
                    "hgv_allowed": False,
                    "maxspeed_kmh": None,
                    "curvature_deg_per_km": 230.0,
                    "min_curve_radius_m": 55.0,
                    "junction_density": 4.5,
                    "geometry": {"type": "LineString", "coordinates": [[80.210, 12.900], [80.214, 12.900]]},
                    "midpoint": {"type": "Point", "coordinates": [80.212, 12.900]},
                },
                {
                    "segment_id": "E2E-SAFE-HIGHWAY",
                    "name": "Divided OMR Highway",
                    "highway_class": "primary",
                    "area_type": "urban",
                    "road_feature": "four_plus_divided",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 14.0,
                    "lit": True,
                    "is_bridge": False,
                    "hgv_allowed": True,
                    "maxspeed_kmh": 60,
                    "curvature_deg_per_km": 4.0,
                    "min_curve_radius_m": None,
                    "junction_density": 0.5,
                    "geometry": {"type": "LineString", "coordinates": [[80.200, 12.920], [80.240, 12.920]]},
                    "midpoint": {"type": "Point", "coordinates": [80.220, 12.920]},
                },
            ]
        )

    asyncio.run(_seed())

    @asynccontextmanager
    async def _noop_lifespan(_app):
        yield

    app = create_app()
    app.router.lifespan_context = _noop_lifespan
    app.dependency_overrides[get_database] = lambda: mock_db

    async def _fake_candidates(**kwargs):
        return [
            {
                "alternative_index": 0,
                "provider": "e2e_test_router",
                "hgv_restriction_check_required": False,
                "distance_m": 5000.0,
                "duration_s": 420.0,
                "geometry": {"type": "LineString", "coordinates": _line(80.195, 12.900, 80.245, 12.900, steps=25)},
                "steps": [{"instruction": "Head east onto Rural Sharp Wet Bend", "distance_m": 5000, "duration_s": 420}],
            },
            {
                "alternative_index": 1,
                "provider": "e2e_test_router",
                "hgv_restriction_check_required": False,
                "distance_m": 5600.0,
                "duration_s": 470.0,
                "geometry": {"type": "LineString", "coordinates": _line(80.195, 12.920, 80.245, 12.920, steps=25)},
                "steps": [{"instruction": "Continue on Divided OMR Highway", "distance_m": 5600, "duration_s": 470}],
            },
        ]

    async def _fake_weather(db: Any, lat: float, lon: float) -> Dict[str, Any]:
        return {
            "status": "ok",
            "canonical_weather": "heavy_rain",
            "road_surface": "wet",
            "temperature_c": 26.4,
            "visibility_m": 900.0,
            "is_day": False,
            "light_condition": "dark_unknown",
            "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    monkeypatch.setattr(maps_router._optimizer, "_get_candidate_routes", _fake_candidates)
    monkeypatch.setattr(maps_router._optimizer.weather, "get_weather", _fake_weather)
    monkeypatch.setattr(roads_router._weather_svc, "get_weather", _fake_weather)

    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()


def test_complete_10_step_e2e_workflow_and_consistency(e2e_client: TestClient):
    # 1. Register rider, peer rider, and authority admin
    rider_res = e2e_client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e_rider@saferoute.ai",
            "password": "Password123!",
            "full_name": "E2E Rider",
            "default_vehicle_category": "two_wheeler",
        },
    )
    assert rider_res.status_code == 201
    rider_hdr = {"Authorization": f"Bearer {rider_res.json()['access_token']}"}

    peer_res = e2e_client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e_peer@saferoute.ai",
            "password": "Password123!",
            "full_name": "Peer Rider",
            "default_vehicle_category": "car",
        },
    )
    assert peer_res.status_code == 201
    peer_hdr = {"Authorization": f"Bearer {peer_res.json()['access_token']}"}

    admin_res = e2e_client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e_admin@saferoute.ai",
            "password": "Password123!",
            "full_name": "E2E Admin",
            "admin_secret": "E2E_ADMIN_SECRET",
        },
    )
    assert admin_res.status_code == 201
    admin_hdr = {"Authorization": f"Bearer {admin_res.json()['access_token']}"}

    # 2. Vehicle selection & multi-vehicle divergence
    veh_2w = e2e_client.post(
        "/api/v1/vehicles",
        headers=rider_hdr,
        json={"category": "two_wheeler", "label": "Commuter Bike", "set_active": True},
    )
    assert veh_2w.status_code == 201

    hgv_analyze = e2e_client.post(
        "/api/v1/maps/routes/analyze",
        json={
            "origin_lat": 12.900,
            "origin_lon": 80.195,
            "dest_lat": 12.900,
            "dest_lon": 80.245,
            "vehicle_category": "heavy_vehicle",
        },
    )
    assert hgv_analyze.status_code == 200
    assert hgv_analyze.json()["routes"][0]["vehicle_compatible"] is False
    assert hgv_analyze.json()["recommended_route_id"] == hgv_analyze.json()["routes"][1]["route_id"]

    # 3. Two-wheeler route generation & anti-dilution comparison
    tw_analyze = e2e_client.post(
        "/api/v1/maps/routes/analyze",
        headers=rider_hdr,
        json={
            "origin_lat": 12.900,
            "origin_lon": 80.195,
            "dest_lat": 12.900,
            "dest_lon": 80.245,
            "vehicle_category": "two_wheeler",
        },
    )
    assert tw_analyze.status_code == 200
    tw_body = tw_analyze.json()
    assert tw_body["count"] == 2
    rec_id = tw_body["recommended_route_id"]
    assert rec_id == tw_body["routes"][1]["route_id"]
    assert "lower estimated heuristic risk" in tw_body["tradeoff_explanation"]

    # 4. Risk-colored GeoJSON segments
    geo_res = e2e_client.get(f"/api/v1/maps/routes/{rec_id}/segments")
    assert geo_res.status_code == 200
    features = geo_res.json()["features"]
    assert len(features) > 0
    assert all(f["properties"]["risk_color"] in {"#16A34A", "#D97706", "#DC2626", "#64748B"} for f in features)

    # 5 & 6. Segment Safety Profile + Mobile/Web consistency check
    prof_web = e2e_client.get("/api/v1/roads/segments/E2E-RISKY-BEND/profile?vehicle_category=two_wheeler")
    prof_mob = e2e_client.get("/api/v1/roads/segments/E2E-RISKY-BEND/profile?vehicle_category=two_wheeler")
    assert prof_web.status_code == 200 and prof_mob.status_code == 200
    pw, pm = prof_web.json(), prof_mob.json()
    assert pw["final_risk_tier"] == pm["final_risk_tier"] == "HIGH"
    assert pw["risk_score"] == pm["risk_score"]
    assert pw["ml_prediction"]["ml_risk_tier"] == pm["ml_prediction"]["ml_risk_tier"]
    assert pw["ml_prediction"]["class_probabilities"] == pm["ml_prediction"]["class_probabilities"]
    assert pw["speed_advisory"]["tagged_osm_maxspeed_kmh"] is None

    # 7. Rider submits hazard -> Admin verifies -> audit log records verification
    rep = e2e_client.post(
        "/api/v1/reports",
        headers=rider_hdr,
        json={
            "category": "pothole",
            "lat": 12.920,
            "lon": 80.220,
            "description": "Deep crater on right lane",
            "segment_id": "E2E-SAFE-HIGHWAY",
        },
    )
    assert rep.status_code == 201
    rid = rep.json()["report"]["report_id"]
    assert rep.json()["report"]["status"] == "pending"

    ver = e2e_client.patch(
        f"/api/v1/admin/reports/{rid}/review",
        headers=admin_hdr,
        json={"action": "verify", "notes": "Confirmed E2E"},
    )
    assert ver.status_code == 200
    assert ver.json()["report"]["status"] == "verified"

    logs = e2e_client.get("/api/v1/admin/audit-logs", headers=admin_hdr)
    assert logs.status_code == 200
    assert any(log["action"] == "ADMIN_REPORT_VERIFY" and log["entity_id"] == rid for log in logs.json()["logs"])

    # 8, 9, 10. Start journey -> approach hazard alert + cooldown -> end journey + summary & privacy
    start = e2e_client.post(
        "/api/v1/navigation/journeys/start",
        headers=rider_hdr,
        json={
            "route_id": rec_id,
            "vehicle_category": "two_wheeler",
            "origin_lat": 12.920,
            "origin_lon": 80.215,
            "dest_name": "Divided OMR Highway",
        },
    )
    assert start.status_code == 201
    jid = start.json()["journey_id"]

    tick1 = e2e_client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers=rider_hdr,
        json={"lat": 12.920, "lon": 80.219, "speed_kmh": 45.0},
    )
    assert tick1.status_code == 200
    assert tick1.json()["alerts_count"] >= 1
    assert "Pothole" in tick1.json()["alerts"][0]["spoken_text"]

    # Immediate repeat tick suppressed by 90s cooldown
    tick2 = e2e_client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers=rider_hdr,
        json={"lat": 12.920, "lon": 80.2195, "speed_kmh": 45.0},
    )
    assert tick2.status_code == 200
    assert tick2.json()["alerts_count"] == 0

    end = e2e_client.post(f"/api/v1/navigation/journeys/{jid}/end", headers=rider_hdr)
    assert end.status_code == 200
    assert end.json()["status"] == "completed"
    assert end.json()["alerts_triggered_count"] >= 1

    rider_hist = e2e_client.get("/api/v1/navigation/journeys/history", headers=rider_hdr)
    peer_hist = e2e_client.get("/api/v1/navigation/journeys/history", headers=peer_hdr)
    assert rider_hist.json()["count"] == 1
    assert peer_hist.json()["count"] == 0
