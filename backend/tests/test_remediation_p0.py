"""Phase 1 Critical Privacy & Safety Regression Tests (P0.1 - P0.4)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import get_database
from backend.app.main import create_app
from backend.app.routers import roads as roads_router
from backend.app.services.route_optimizer import RouteOptimizer
from ml.src.api import get_ml_service


@pytest.fixture()
def p0_client(monkeypatch):
    monkeypatch.setenv("ADMIN_BOOTSTRAP_SECRET", "P0_ADMIN_SECRET")
    get_settings.cache_clear()
    mock_db = AsyncMongoMockClient()["p0_remediation_test"]

    async def _seed():
        await ensure_indexes(mock_db)
        await mock_db["road_segments"].insert_many(
            [
                {
                    "segment_id": "SEG-PUBLIC-1",
                    "osm_way_id": 81001,
                    "name": "OMR Perungudi Link",
                    "highway_class": "secondary",
                    "area_type": "urban",
                    "road_feature": "two_lane",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 8.0,
                    "lit": True,
                    "oneway": "no",
                    "layer": 0,
                    "hgv_allowed": True,
                    "car_allowed": True,
                    "two_wheeler_allowed": True,
                    "geometry": {"type": "LineString", "coordinates": [[80.2400, 12.9600], [80.2450, 12.9600]]},
                    "midpoint": {"type": "Point", "coordinates": [80.2425, 12.9600]},
                }
            ]
        )

    asyncio.run(_seed())

    @asynccontextmanager
    async def _noop_lifespan(_app):
        yield

    app = create_app()
    app.router.lifespan_context = _noop_lifespan
    app.dependency_overrides[get_database] = lambda: mock_db

    async def _fake_weather(db: Any, lat: float, lon: float) -> Dict[str, Any]:
        return {"status": "ok", "canonical_weather": "fine", "road_surface": "dry", "visibility_m": 10000.0, "is_day": True}

    monkeypatch.setattr(roads_router._weather_svc, "get_weather", _fake_weather)

    with TestClient(app) as client:
        yield client, mock_db

    get_settings.cache_clear()


def _reg(client: TestClient, email: str, name: str, admin_secret: str | None = None):
    payload: Dict[str, Any] = {
        "email": email,
        "password": "StrongPassword123!",
        "full_name": name,
        "default_vehicle_category": "car",
    }
    if admin_secret:
        payload["admin_secret"] = admin_secret
    res = client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201, res.text
    return res.json()["access_token"], res.json()["user"]


def test_p01_hazard_report_privacy_and_rbac(p0_client):
    client, _ = p0_client
    alice_tok, _ = _reg(client, "alice@example.com", "Alice PrivateReporter")
    bob_tok, _ = _reg(client, "bob@example.com", "Bob Bystander")
    adm_tok, _ = _reg(client, "adm@saferoute.ai", "Chief Authority", admin_secret="P0_ADMIN_SECRET")

    create_res = client.post(
        "/api/v1/reports",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={
            "category": "pothole",
            "lat": 12.960012,
            "lon": 80.242567,
            "description": "Private note with Alice phone 9876543210 near my driveway",
            "segment_id": "SEG-PUBLIC-1",
            "image_url": "https://cdn.example.org/private-photo.jpg",
        },
    )
    assert create_res.status_code == 201
    rid = create_res.json()["report"]["report_id"]

    # Anonymous GET /reports only exposes public allowlist (rounded ~11m coords, NO PII/description/image_url)
    pub_list = client.get("/api/v1/reports")
    assert pub_list.status_code == 200
    assert pub_list.json()["scope"] == "public_allowlisted"
    item = pub_list.json()["reports"][0]
    for forbidden_key in ("user_id", "reporter_name", "description", "image_url", "reported_while_stopped"):
        assert forbidden_key not in item
    assert item["location_precision"] == "approx_11m"
    assert item["location"]["coordinates"] == [80.2426, 12.96]

    # Public /roads/hazards/nearby and segment profile must also sanitize hazards
    nearby = client.get("/api/v1/roads/hazards/nearby?lat=12.9600&lon=80.2425&radius_m=500")
    assert nearby.status_code == 200
    for hz in nearby.json()["hazards"]:
        assert "reporter_name" not in hz
        assert "description" not in hz
        assert "user_id" not in hz

    # Anonymous GET /reports/{id} -> 401
    assert client.get(f"/api/v1/reports/{rid}").status_code == 401

    # Bob (other user) GET /reports/{id} -> 403
    assert client.get(f"/api/v1/reports/{rid}", headers={"Authorization": f"Bearer {bob_tok}"}).status_code == 403

    # Alice (owner) GET /reports/{id} -> 200 with owner fields, but verify admin verifies without leaking admin_email
    client.patch(
        f"/api/v1/admin/reports/{rid}/review",
        headers={"Authorization": f"Bearer {adm_tok}"},
        json={"action": "verify", "notes": "Patrol confirmed"},
    )
    alice_detail = client.get(f"/api/v1/reports/{rid}", headers={"Authorization": f"Bearer {alice_tok}"})
    assert alice_detail.status_code == 200
    assert alice_detail.json()["report"]["description"].startswith("Private note")
    assert "admin_email" not in alice_detail.json()["verification_history"][0]

    # Admin GET /reports/{id} -> 200 with reporter audit fields
    adm_detail = client.get(f"/api/v1/reports/{rid}", headers={"Authorization": f"Bearer {adm_tok}"})
    assert adm_detail.status_code == 200
    assert adm_detail.json()["report"]["reporter_name"] == "Alice PrivateReporter"
    assert adm_detail.json()["verification_history"][0]["admin_email"] == "adm@saferoute.ai"


def test_p02_prohibited_roads_hard_constraints(monkeypatch):
    mock_db = AsyncMongoMockClient()["p02_prohibited_test"]

    async def _seed():
        # Route 0 crosses a motorway (prohibited for two_wheeler), closed barrier for car, and hgv_allowed=False
        # Route 1 is clean compliant secondary road
        await mock_db["road_segments"].insert_many(
            [
                {
                    "segment_id": "MOTO-PROHIBITED",
                    "osm_way_id": 2001,
                    "name": "Expressway Motorway Ramp",
                    "highway_class": "motorway",
                    "area_type": "rural",
                    "road_feature": "four_plus_divided",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 12.0,
                    "lit": True,
                    "oneway": "no",
                    "hgv_allowed": False,
                    "car_allowed": True,
                    "two_wheeler_allowed": False,
                    "geometry": {"type": "LineString", "coordinates": [[80.10, 12.80], [80.13, 12.80]]},
                    "midpoint": {"type": "Point", "coordinates": [80.115, 12.80]},
                },
                {
                    "segment_id": "CLOSED-BRIDGE-CAR",
                    "osm_way_id": 2002,
                    "name": "Closed Service Causeway",
                    "highway_class": "secondary",
                    "area_type": "rural",
                    "road_feature": "two_lane",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 6.0,
                    "lit": True,
                    "oneway": "no",
                    "is_closed": True,
                    "access_tag": "no",
                    "hgv_allowed": False,
                    "car_allowed": False,
                    "two_wheeler_allowed": False,
                    "geometry": {"type": "LineString", "coordinates": [[80.13, 12.80], [80.16, 12.80]]},
                    "midpoint": {"type": "Point", "coordinates": [80.145, 12.80]},
                },
                {
                    "segment_id": "COMPLIANT-ALT",
                    "osm_way_id": 2003,
                    "name": "Compliant Parallel Link",
                    "highway_class": "secondary",
                    "area_type": "rural",
                    "road_feature": "two_lane",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 7.5,
                    "lit": True,
                    "oneway": "no",
                    "hgv_allowed": True,
                    "car_allowed": True,
                    "two_wheeler_allowed": True,
                    "geometry": {"type": "LineString", "coordinates": [[80.10, 12.82], [80.16, 12.82]]},
                    "midpoint": {"type": "Point", "coordinates": [80.13, 12.82]},
                },
            ]
        )

    asyncio.run(_seed())
    optimizer = RouteOptimizer()

    async def _both_candidates(**kwargs):
        return [
            {
                "alternative_index": 0,
                "provider": "test",
                "hgv_restriction_check_required": False,
                "distance_m": 6500.0,
                "duration_s": 400.0,
                "geometry": {"type": "LineString", "coordinates": [[80.10, 12.80], [80.13, 12.80], [80.16, 12.80]]},
                "steps": [],
            },
            {
                "alternative_index": 1,
                "provider": "test",
                "hgv_restriction_check_required": False,
                "distance_m": 7400.0,
                "duration_s": 520.0,
                "geometry": {"type": "LineString", "coordinates": [[80.10, 12.82], [80.13, 12.82], [80.16, 12.82]]},
                "steps": [],
            },
        ]

    async def _only_prohibited(**kwargs):
        return [(await _both_candidates(**kwargs))[0]]

    async def _fake_weather(db, lat, lon):
        return {"status": "ok", "canonical_weather": "fine", "road_surface": "dry", "is_day": True}

    monkeypatch.setattr(optimizer.weather, "get_weather", _fake_weather)
    monkeypatch.setattr(optimizer, "_get_candidate_routes", _both_candidates)
    ml_svc = get_ml_service()

    for veh in ("two_wheeler", "car", "heavy_vehicle"):
        res = asyncio.run(optimizer.analyze_routes(mock_db, 12.80, 80.10, 12.80, 80.16, veh, ml_svc))
        assert res["route_status"] == "COMPLIANT_ROUTES_AVAILABLE"
        assert res["routes"][0]["vehicle_compatible"] is False
        assert res["routes"][0]["route_risk_label"] == "PROHIBITED"
        assert res["recommended_route_id"] == res["routes"][1]["route_id"]

    # When NO compliant route exists -> explicit NO_COMPLIANT_ROUTE
    monkeypatch.setattr(optimizer, "_get_candidate_routes", _only_prohibited)
    no_comp = asyncio.run(optimizer.analyze_routes(mock_db, 12.80, 80.10, 12.80, 80.16, "car", ml_svc))
    assert no_comp["route_status"] == "NO_COMPLIANT_ROUTE"
    assert no_comp["recommended_route_id"] is None
    assert no_comp["fastest_route_id"] is None
    assert "NO COMPLIANT ROUTE" in no_comp["tradeoff_explanation"]

    # Unknown vehicle profile -> hard rejection
    unk_veh = asyncio.run(optimizer.analyze_routes(mock_db, 12.80, 80.10, 12.80, 80.16, "hovercraft", ml_svc))
    assert unk_veh["route_status"] == "NO_COMPLIANT_ROUTE"
    assert unk_veh["recommended_route_id"] is None


def test_p03_projected_map_matching_edge_cases():
    opt = RouteOptimizer()
    # Slice moving east at lat=12.90 from lon 80.200 -> 80.204 (~434m)
    slice_east = [[80.200, 12.9000], [80.202, 12.9000], [80.204, 12.9000]]

    # 1. Opposite one-way carriageway vs matching carriageway on divided highway (separated by ~20m)
    opp_oneway = {
        "segment_id": "OPP-WESTBOUND",
        "osm_way_id": 3001,
        "highway_class": "trunk",
        "oneway": "yes",
        "layer": 0,
        "geometry": {"type": "LineString", "coordinates": [[80.204, 12.90008], [80.200, 12.90008]]},  # ~9m away but WESTBOUND!
    }
    same_oneway = {
        "segment_id": "SAME-EASTBOUND",
        "osm_way_id": 3002,
        "highway_class": "trunk",
        "oneway": "yes",
        "layer": 0,
        "geometry": {"type": "LineString", "coordinates": [[80.200, 12.89990], [80.204, 12.89990]]},  # ~11m away EASTBOUND
    }
    seg, st, _ = opt.match_slice_to_db_segment(
        slice_east,
        opt._build_spatial_index_candidates([opp_oneway, same_oneway]),
    )
    assert st == "matched"
    assert seg is not None and seg["segment_id"] == "SAME-EASTBOUND"

    # 2. Perpendicular flyover crossing at midpoint (same midpoint!) vs aligned ground highway
    perp_flyover = {
        "segment_id": "FLYOVER-NS",
        "osm_way_id": 3003,
        "highway_class": "primary",
        "oneway": "no",
        "layer": 1,
        "geometry": {"type": "LineString", "coordinates": [[80.202, 12.8980], [80.202, 12.9020]]},
    }
    aligned_ground = {
        "segment_id": "GROUND-EW",
        "osm_way_id": 3004,
        "highway_class": "primary",
        "oneway": "no",
        "layer": 0,
        "geometry": {"type": "LineString", "coordinates": [[80.200, 12.90015], [80.204, 12.90015]]},
    }
    seg2, st2, _ = opt.match_slice_to_db_segment(
        slice_east,
        opt._build_spatial_index_candidates([perp_flyover, aligned_ground]),
    )
    assert st2 == "matched"
    assert seg2 is not None and seg2["segment_id"] == "GROUND-EW"

    # 3. Parallel service road slightly closer (~12m) vs trunk highway (~16m) -> close tie or trunk preference;
    # Test explicit ambiguous state when two identical-class lanes compete within margin
    dup_a = {
        "segment_id": "COMPETE-A",
        "osm_way_id": 4001,
        "highway_class": "secondary",
        "oneway": "no",
        "geometry": {"type": "LineString", "coordinates": [[80.200, 12.90005], [80.204, 12.90005]]},
    }
    dup_b = {
        "segment_id": "COMPETE-B",
        "osm_way_id": 4002,
        "highway_class": "secondary",
        "oneway": "no",
        "geometry": {"type": "LineString", "coordinates": [[80.200, 12.89995], [80.204, 12.89995]]},
    }
    seg3, st3, meta3 = opt.match_slice_to_db_segment(
        slice_east,
        opt._build_spatial_index_candidates([dup_a, dup_b]),
    )
    assert seg3 is None
    assert st3 == "ambiguous"
    assert "candidate_ids" in meta3

    # 4. Far segment (>60m) -> unmatched
    far_seg = {
        "segment_id": "FAR-ROAD",
        "osm_way_id": 4009,
        "highway_class": "primary",
        "geometry": {"type": "LineString", "coordinates": [[80.200, 12.9020], [80.204, 12.9020]]},
    }
    seg4, st4, _ = opt.match_slice_to_db_segment(
        slice_east,
        opt._build_spatial_index_candidates([far_seg]),
    )
    assert seg4 is None and st4 == "unmatched"


def test_p04_direction_and_route_aware_navigation_alerts(p0_client):
    client, mock_db = p0_client
    rider_tok, _ = _reg(client, "navp04@example.com", "Nav P04")
    adm_tok, _ = _reg(client, "admp04@saferoute.ai", "Admin P04", admin_secret="P0_ADMIN_SECRET")
    r_hdr = {"Authorization": f"Bearer {rider_tok}"}
    a_hdr = {"Authorization": f"Bearer {adm_tok}"}

    # Seed an active route going East along lat=12.9600 from lon=80.2400 -> 80.2500
    route_id = "ROUTE-EW-CORRIDOR"
    asyncio.run(
        mock_db["routes"].insert_one(
            {
                "route_id": route_id,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[80.2400, 12.9600], [80.2450, 12.9600], [80.2500, 12.9600]],
                },
            }
        )
    )

    # Hazard A: Ahead on route at lon=80.2435 (lat=12.9600)
    # Hazard B: Behind user at lon=80.2405 (lat=12.9600)
    # Hazard C: Parallel side street 110m north at lat=12.9610, lon=80.2435 (off route corridor > 60m)
    hz_ahead = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={"category": "pothole", "lat": 12.9600, "lon": 80.2435, "description": "Ahead pothole"},
    ).json()["report"]["report_id"]
    hz_behind = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={"category": "oil_spill", "lat": 12.9600, "lon": 80.2405, "description": "Behind oil"},
    ).json()["report"]["report_id"]
    hz_parallel = client.post(
        "/api/v1/reports",
        headers=r_hdr,
        json={"category": "fallen_tree", "lat": 12.9610, "lon": 80.2435, "description": "Parallel tree"},
    ).json()["report"]["report_id"]

    # Verify ahead + behind; keep parallel pending (or verified)
    for rid in (hz_behind, hz_parallel):
        client.patch(f"/api/v1/admin/reports/{rid}/review", headers=a_hdr, json={"action": "verify"})

    jid = client.post(
        "/api/v1/navigation/journeys/start",
        headers=r_hdr,
        json={"route_id": route_id, "vehicle_category": "two_wheeler", "origin_lat": 12.9600, "origin_lon": 80.2415},
    ).json()["journey_id"]

    # User at lon=80.2420 heading East (90 deg) -> should ONLY trigger hz_ahead (ignoring hz_behind & hz_parallel!)
    t1 = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers=r_hdr,
        json={"lat": 12.9600, "lon": 80.2420, "speed_kmh": 45.0, "heading_deg": 90.0},
    ).json()
    assert t1["alert_evaluation_mode"] == "active_route_corridor"
    assert [a["ref_id"] for a in t1["alerts"]] == [hz_ahead]
    assert t1["alerts"][0]["is_verified"] is False

    # Same unverified state within cooldown -> suppressed
    t2 = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers=r_hdr,
        json={"lat": 12.9600, "lon": 80.2422, "speed_kmh": 45.0, "heading_deg": 90.0},
    ).json()
    assert t2["alerts_count"] == 0

    # Admin verifies hz_ahead -> escalation MUST NOT be suppressed by cooldown!
    client.patch(f"/api/v1/admin/reports/{hz_ahead}/review", headers=a_hdr, json={"action": "verify"})
    t3 = client.post(
        f"/api/v1/navigation/journeys/{jid}/location",
        headers=r_hdr,
        json={"lat": 12.9600, "lon": 80.2424, "speed_kmh": 45.0, "heading_deg": 90.0},
    ).json()
    assert t3["alerts_count"] == 1
    assert t3["alerts"][0]["is_verified"] is True

    # Off-route with missing/uncertain heading -> degraded approximate mode flagged explicitly
    jid_off = client.post(
        "/api/v1/navigation/journeys/start",
        headers=r_hdr,
        json={"vehicle_category": "car", "origin_lat": 12.9610, "origin_lon": 80.2430},
    ).json()["journey_id"]
    off_uncertain = client.post(
        f"/api/v1/navigation/journeys/{jid_off}/location",
        headers=r_hdr,
        json={"lat": 12.9610, "lon": 80.2430, "speed_kmh": 40.0, "heading_deg": None},
    ).json()
    assert off_uncertain["alert_evaluation_mode"] == "approximate_proximity_uncertain_heading"
    assert off_uncertain["alerts"][0]["direction_uncertain"] is True
