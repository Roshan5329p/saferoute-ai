"""Phase 4 verification suite: Geometry Analyzer, Road Intelligence, and Risk-Aware Route Optimizer."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import List

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import get_database
from backend.app.main import create_app
from backend.app.routers import maps as maps_router
from backend.app.services.geometry_analyzer import (
    compute_polyline_metrics,
    parse_osm_way_to_segments,
    split_polyline_into_chunks,
)
from backend.app.services.road_intelligence import RoadIntelligenceEngine
from backend.app.services.route_optimizer import RouteOptimizer
from ml.src.api import get_ml_service


def _straight_coords(start_lon: float, start_lat: float, end_lon: float, end_lat: float, steps: int = 20) -> List[List[float]]:
    return [
        [
            round(start_lon + (end_lon - start_lon) * (i / steps), 6),
            round(start_lat + (end_lat - start_lat) * (i / steps), 6),
        ]
        for i in range(steps + 1)
    ]


def test_geometry_analyzer_curvature_and_osm_honesty():
    # Straight 1km corridor
    straight = _straight_coords(80.2000, 12.9000, 80.2090, 12.9000, steps=10)
    m_straight = compute_polyline_metrics(straight)
    assert m_straight["road_geometry"] == "straight"
    assert m_straight["length_m"] > 900.0

    # Sharp hairpin / 90-degree tight bend
    sharp = [
        [80.2000, 12.9000],
        [80.2005, 12.9000],
        [80.2007, 12.9003],
        [80.2003, 12.9006],
        [80.1998, 12.9006],
    ]
    m_sharp = compute_polyline_metrics(sharp)
    assert m_sharp["road_geometry"] == "sharp_curve"
    assert m_sharp["min_curve_radius_m"] is not None
    assert m_sharp["min_curve_radius_m"] < 120.0

    # Splitting a 1.5km line produces <=500m chunks
    long_line = _straight_coords(80.2000, 12.9000, 80.2140, 12.9000, steps=3)
    chunks = split_polyline_into_chunks(long_line, max_length_m=500.0)
    assert len(chunks) >= 3
    for ch in chunks:
        assert compute_polyline_metrics(ch)["length_m"] <= 510.0

    # OSM parser must NOT invent missing maxspeed or surface
    sparse_way = {
        "id": 777111,
        "nodes": [1, 2, 3],
        "tags": {"highway": "tertiary", "name": "Village Link Road"},
        "geometry": [
            {"lat": 12.8500, "lon": 80.1500},
            {"lat": 12.8510, "lon": 80.1510},
            {"lat": 12.8520, "lon": 80.1520},
        ],
    }
    segs = parse_osm_way_to_segments(sparse_way, {1: 1, 2: 3, 3: 1}, "TestCorridor", "rural")
    assert len(segs) == 1
    assert segs[0]["maxspeed_kmh"] is None
    assert segs[0]["surface"] is None
    assert "maxspeed" in segs[0]["missing_osm_tags"]
    assert segs[0]["junction_density"] > 0.0


def test_road_intelligence_vehicle_divergence_and_unknown_preservation():
    engine = RoadIntelligenceEngine()
    ml_svc = get_ml_service()

    # Same loose-surface rural bridge segment assessed across 3 vehicle classes
    seg = {
        "segment_id": "TEST-SEG-BRIDGE",
        "name": "Rural Canal Bridge",
        "area_type": "rural",
        "road_feature": "two_lane",
        "road_geometry": "sharp_curve",
        "surface": "gravel",
        "width_m": 4.8,
        "lit": False,
        "is_bridge": True,
        "maxheight_m": 3.5,
        "maxweight_t": 10.0,
        "hgv_allowed": True,
        "maxspeed_kmh": None,
        "curvature_deg_per_km": 220.0,
        "min_curve_radius_m": 55.0,
        "junction_density": 1.0,
    }
    wet_night_weather = {
        "status": "ok",
        "canonical_weather": "heavy_rain",
        "road_surface": "wet",
        "visibility_m": 800.0,
        "is_day": False,
        "light_condition": "dark_unknown",
    }

    p_2w = engine.assess_segment(seg, wet_night_weather, "two_wheeler", [], [], ml_svc)
    p_car = engine.assess_segment(seg, wet_night_weather, "car", [], [], ml_svc)
    p_hgv = engine.assess_segment(
        seg,
        wet_night_weather,
        "heavy_vehicle",
        [],
        [],
        ml_svc,
        vehicle_specs={"height_m": 4.0, "weight_tons": 14.0, "width_m": 2.4},
    )

    assert any(a["rule"] == "TWO_WHEELER_LOOSE_SURFACE" for a in p_2w["contextual_assessment"]["adjustments"])
    assert p_car["is_vehicle_prohibited"] is False
    assert p_hgv["is_vehicle_prohibited"] is True
    assert p_hgv["final_risk_tier"] == "HIGH"
    assert p_2w["speed_advisory"]["tagged_osm_maxspeed_kmh"] is None
    assert "No verified legal speed limit" in p_2w["speed_advisory"]["advisory_text"]

    # Sparse/unknown segment with offline weather -> must stay UNKNOWN, never LOW
    sparse_seg = {"segment_id": "SPARSE-01", "hgv_allowed": True}
    p_unk = engine.assess_segment(sparse_seg, {"status": "unavailable"}, "car", [], [], ml_svc)
    assert p_unk["final_risk_tier"] == "UNKNOWN"
    assert p_unk["risk_score"] is None
    assert p_unk["data_confidence"] == "insufficient"


def test_route_optimizer_anti_dilution_and_hgv_prohibition(monkeypatch):
    mock_db = AsyncMongoMockClient()["route_opt_test"]

    async def _seed():
        # Route A (20km straight corridor) has ONE 300m dangerous wet sharp curve with a verified pothole around lon=80.220
        await mock_db["road_segments"].insert_one(
            {
                "segment_id": "DANGER-CURVE-300M",
                "name": "Danger Bend",
                "area_type": "rural",
                "road_feature": "two_lane",
                "road_geometry": "sharp_curve",
                "surface": "gravel",
                "width_m": 4.5,
                "lit": False,
                "is_bridge": True,
                "hgv_allowed": False,
                "maxspeed_kmh": None,
                "curvature_deg_per_km": 240.0,
                "min_curve_radius_m": 50.0,
                "junction_density": 5.0,
                "geometry": {"type": "LineString", "coordinates": [[80.219, 12.900], [80.222, 12.900]]},
                "midpoint": {"type": "Point", "coordinates": [80.2205, 12.900]},
            }
        )
        await mock_db["hazard_reports"].insert_one(
            {
                "report_id": "HZ-VER-1",
                "category": "pothole",
                "status": "verified",
                "location": {"type": "Point", "coordinates": [80.2205, 12.900]},
            }
        )
        # Route B (21.5km) passes through well-attributed divided straight highway segments
        for i in range(5):
            lon0 = 80.15 + i * 0.04
            lon1 = lon0 + 0.04
            await mock_db["road_segments"].insert_one(
                {
                    "segment_id": f"SAFE-DIV-{i}",
                    "osm_way_id": 5000 + i,
                    "name": "Divided Safe Highway",
                    "area_type": "urban",
                    "road_feature": "four_plus_divided",
                    "road_geometry": "straight",
                    "surface": "asphalt",
                    "width_m": 14.0,
                    "lit": True,
                    "is_bridge": False,
                    "hgv_allowed": True,
                    "maxspeed_kmh": 60,
                    "curvature_deg_per_km": 5.0,
                    "min_curve_radius_m": None,
                    "junction_density": 0.5,
                    "geometry": {"type": "LineString", "coordinates": [[lon0, 12.920], [lon1, 12.920]]},
                    "midpoint": {"type": "Point", "coordinates": [(lon0 + lon1) / 2, 12.920]},
                }
            )

    asyncio.run(_seed())

    optimizer = RouteOptimizer()

    async def _fake_candidates(**kwargs):
        return [
            {
                "alternative_index": 0,
                "provider": "test_mock",
                "hgv_restriction_check_required": False,
                "distance_m": 20000.0,
                "duration_s": 1800.0,
                "geometry": {"type": "LineString", "coordinates": _straight_coords(80.15, 12.900, 80.33, 12.900, steps=60)},
                "steps": [],
            },
            {
                "alternative_index": 1,
                "provider": "test_mock",
                "hgv_restriction_check_required": False,
                "distance_m": 21500.0,
                "duration_s": 2000.0,
                "geometry": {"type": "LineString", "coordinates": _straight_coords(80.15, 12.920, 80.34, 12.920, steps=60)},
                "steps": [],
            },
        ]

    async def _fake_weather(db, lat, lon):
        return {
            "status": "ok",
            "canonical_weather": "heavy_rain",
            "road_surface": "wet",
            "visibility_m": 900.0,
            "is_day": False,
            "light_condition": "dark_unknown",
        }

    monkeypatch.setattr(optimizer, "_get_candidate_routes", _fake_candidates)
    monkeypatch.setattr(optimizer.weather, "get_weather", _fake_weather)

    ml_svc = get_ml_service()

    # 1. Two-wheeler: Route A's short dangerous curve must NOT be diluted away; Route B must be recommended
    res_2w = asyncio.run(optimizer.analyze_routes(mock_db, 12.90, 80.15, 12.90, 80.33, "two_wheeler", ml_svc))
    rt_a, rt_b = res_2w["routes"][0], res_2w["routes"][1]
    assert rt_a["high_risk_segment_count"] >= 1
    assert rt_a["composite_risk_score"] > rt_b["composite_risk_score"]
    assert res_2w["recommended_route_id"] == rt_b["route_id"]
    assert "lower estimated heuristic risk" in res_2w["tradeoff_explanation"]

    # 2. Heavy vehicle: Route A crosses hgv_allowed=False -> incompatible and NEVER recommended
    res_hgv = asyncio.run(optimizer.analyze_routes(mock_db, 12.90, 80.15, 12.90, 80.33, "heavy_vehicle", ml_svc))
    assert res_hgv["routes"][0]["vehicle_compatible"] is False
    assert res_hgv["routes"][1]["vehicle_compatible"] is True
    assert res_hgv["recommended_route_id"] == res_hgv["routes"][1]["route_id"]


def test_phase4_api_endpoints_and_curve_navigation_alert(monkeypatch):
    monkeypatch.setenv("ADMIN_BOOTSTRAP_SECRET", "TEST_ADMIN_4")
    get_settings.cache_clear()
    mock_db = AsyncMongoMockClient()["phase4_api_test"]

    async def _seed():
        await ensure_indexes(mock_db)
        await mock_db["road_segments"].insert_one(
            {
                "segment_id": "OSM-CURVE-99",
                "name": "Kovalam Coastal Bend",
                "area_type": "rural",
                "road_feature": "two_lane",
                "road_geometry": "sharp_curve",
                "surface": "asphalt",
                "width_m": 7.0,
                "lit": False,
                "is_bridge": False,
                "hgv_allowed": True,
                "maxspeed_kmh": None,
                "curvature_deg_per_km": 210.0,
                "min_curve_radius_m": 65.0,
                "junction_density": 1.0,
                "geometry": {"type": "LineString", "coordinates": [[80.240, 12.790], [80.243, 12.792]]},
                "midpoint": {"type": "Point", "coordinates": [80.2415, 12.791]},
            }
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
                "provider": "test_mock",
                "hgv_restriction_check_required": False,
                "distance_m": 1200.0,
                "duration_s": 120.0,
                "geometry": {"type": "LineString", "coordinates": [[80.238, 12.789], [80.2415, 12.791], [80.245, 12.793]]},
                "steps": [],
            }
        ]

    async def _fake_weather(db, lat, lon):
        return {"status": "ok", "canonical_weather": "fine", "road_surface": "dry", "visibility_m": 10000.0, "is_day": True}

    monkeypatch.setattr(maps_router._optimizer, "_get_candidate_routes", _fake_candidates)
    monkeypatch.setattr(maps_router._optimizer.weather, "get_weather", _fake_weather)

    with TestClient(app) as client:
        an = client.post(
            "/api/v1/maps/routes/analyze",
            json={
                "origin_lat": 12.789,
                "origin_lon": 80.238,
                "dest_lat": 12.793,
                "dest_lon": 80.245,
                "vehicle_category": "two_wheeler",
            },
        )
        assert an.status_code == 200
        rid = an.json()["routes"][0]["route_id"]

        seg_geo = client.get(f"/api/v1/maps/routes/{rid}/segments")
        assert seg_geo.status_code == 200
        assert seg_geo.json()["type"] == "FeatureCollection"
        assert seg_geo.json()["count"] >= 1

        # Register & test sharp curve navigation alert
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "nav4@example.com", "password": "Password123!", "full_name": "Nav Rider"},
        ).json()
        hdr = {"Authorization": f"Bearer {reg['access_token']}"}
        jid = client.post(
            "/api/v1/navigation/journeys/start",
            headers=hdr,
            json={"vehicle_category": "two_wheeler", "origin_lat": 12.789, "origin_lon": 80.238},
        ).json()["journey_id"]

        loc = client.post(
            f"/api/v1/navigation/journeys/{jid}/location",
            headers=hdr,
            json={"lat": 12.7900, "lon": 80.2400, "speed_kmh": 50.0, "heading_deg": 55.0},
        )
        assert loc.status_code == 200
        assert loc.json()["alerts_count"] >= 1
        assert "Sharp curve" in loc.json()["alerts"][0]["spoken_text"]

    get_settings.cache_clear()
