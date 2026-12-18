"""Phase 3 Geospatial CRS Units, Unknown/Stale Semantics & Route Sensitivity Tests (P1.1 - P1.3)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

from backend.app.config import get_settings
from backend.app.services.geo_utils import (
    bbox_pad_degrees,
    geodesic_distance_m,
    point_to_line_distance_m,
    utm_epsg_for_lat_lon,
)
from backend.app.services.road_intelligence import RoadIntelligenceEngine
from backend.app.services.route_optimizer import RouteOptimizer
from ml.src.api import get_ml_service


def test_p11_utm_crs_and_geodesic_distances_across_latitudes():
    # Equatorial UTM zone (North vs South)
    assert utm_epsg_for_lat_lon(0.5, 3.0) == 32631
    assert utm_epsg_for_lat_lon(-0.5, 3.0) == 32731
    # Chennai (~13N, 80.23E) -> UTM 44N
    assert utm_epsg_for_lat_lon(12.9915, 80.2337) == 32644
    # London (~51.5N, -0.1E) -> UTM 30N
    assert utm_epsg_for_lat_lon(51.5074, -0.1278) == 32630

    # At London (51.5N) 1 degree lon is ~69.4 km, at Chennai (13N) ~108.5 km; 100m offset north must measure ~100m in metres at BOTH latitudes
    for lat, lon in ((0.0, 20.0), (12.9915, 80.2337), (51.5074, -0.1278)):
        dlat_100, _ = bbox_pad_degrees(lat, 100.0)
        line = [[lon - 0.01, lat], [lon + 0.01, lat]]
        perp_m = point_to_line_distance_m(lat + dlat_100, lon, line)
        assert 98.0 <= perp_m <= 102.0, f"Unexpected projected distance {perp_m}m at lat={lat}"

        geo_d = geodesic_distance_m(lat, lon, lat + dlat_100, lon)
        assert 98.0 <= geo_d <= 102.0


def test_p13_distinct_unknown_stale_provider_outage_and_ood_states():
    engine = RoadIntelligenceEngine()
    ml_svc = get_ml_service()
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)

    well_attributed = {
        "segment_id": "STATE-SEG-1",
        "area_type": "rural",
        "road_feature": "two_lane",
        "road_geometry": "straight",
        "surface": "asphalt",
        "width_m": 7.0,
        "hgv_allowed": True,
        "car_allowed": True,
        "two_wheeler_allowed": True,
    }
    ok_weather = {"status": "ok", "canonical_weather": "fine", "road_surface": "dry", "is_day": True}

    # 1. Empty / unmapped segment -> UNKNOWN_NO_COVERAGE, never LOW
    empty_prof = engine.assess_segment(
        {"segment_id": "EMPTY-1"}, ok_weather, "car", [], [], ml_svc, now=now, map_match_status="unmatched"
    )
    assert empty_prof["final_risk_tier"] == "UNKNOWN"
    assert empty_prof["risk_score"] is None
    assert empty_prof["data_state"] == "UNKNOWN_NO_COVERAGE"

    # 2. Failed weather provider -> explicit PROVIDER_FAILURE
    fail_prof = engine.assess_segment(
        well_attributed, {"status": "unavailable"}, "car", [], [], ml_svc, now=now
    )
    assert fail_prof["data_state"] == "PROVIDER_FAILURE"

    # 3. Stale active hazard (>7 days old, not yet expired) -> explicit STALE_DATA
    stale_hz = {
        "report_id": "HZ-STALE",
        "category": "pothole",
        "status": "verified",
        "location": {"type": "Point", "coordinates": [80.23, 12.99]},
        "reported_at": now - timedelta(days=9),
        "expires_at": now + timedelta(days=5),
    }
    stale_prof = engine.assess_segment(
        well_attributed, ok_weather, "car", [stale_hz], [], ml_svc, now=now
    )
    assert stale_prof["data_state"] == "STALE_DATA"

    # 4. Expired hazard -> must NOT inflate risk score
    expired_hz = {
        "report_id": "HZ-EXPIRED",
        "category": "pothole",
        "status": "verified",
        "location": {"type": "Point", "coordinates": [80.23, 12.99]},
        "reported_at": now - timedelta(days=20),
        "expires_at": now - timedelta(days=1),
    }
    exp_prof = engine.assess_segment(
        well_attributed, ok_weather, "car", [expired_hz], [], ml_svc, now=now
    )
    assert len(exp_prof["verified_hazards"]) == 0
    assert exp_prof["final_risk_tier"] == "LOW"


def test_p12_route_scoring_coverage_sensitivity_and_baseline(monkeypatch):
    mock_db = AsyncMongoMockClient()["p12_scoring_test"]

    async def _seed():
        # Clean covered corridor
        await mock_db["road_segments"].insert_one(
            {
                "segment_id": "COV-LOW-1",
                "osm_way_id": 7001,
                "name": "Covered Low Corridor",
                "highway_class": "primary",
                "area_type": "urban",
                "road_feature": "four_plus_divided",
                "road_geometry": "straight",
                "surface": "asphalt",
                "width_m": 12.0,
                "lit": True,
                "oneway": "no",
                "hgv_allowed": True,
                "car_allowed": True,
                "two_wheeler_allowed": True,
                "geometry": {"type": "LineString", "coordinates": [[80.20, 12.90], [80.24, 12.90]]},
                "midpoint": {"type": "Point", "coordinates": [80.22, 12.90]},
            }
        )

    asyncio.run(_seed())
    opt = RouteOptimizer()

    async def _candidates(**kwargs):
        return [
            {
                "alternative_index": 0,
                "provider": "test",
                "hgv_restriction_check_required": False,
                "distance_m": 4400.0,
                "duration_s": 360.0,
                "geometry": {"type": "LineString", "coordinates": [[80.20, 12.90], [80.24, 12.90]]},
                "steps": [],
            },
            {
                "alternative_index": 1,
                "provider": "test",
                "hgv_restriction_check_required": False,
                "distance_m": 5000.0,
                "duration_s": 420.0,
                # Completely outside mapped coverage (lat 13.05) -> must stay INSUFFICIENT_DATA with null composite_risk_score
                "geometry": {"type": "LineString", "coordinates": [[80.20, 13.05], [80.24, 13.05]]},
                "steps": [],
            },
        ]

    async def _fake_weather(db, lat, lon):
        return {"status": "ok", "canonical_weather": "fine", "road_surface": "dry", "is_day": True}

    monkeypatch.setattr(opt, "_get_candidate_routes", _candidates)
    monkeypatch.setattr(opt.weather, "get_weather", _fake_weather)

    ml_svc = get_ml_service()
    res = asyncio.run(opt.analyze_routes(mock_db, 12.90, 80.20, 12.90, 80.24, "car", ml_svc))
    covered_rt, unmapped_rt = res["routes"][0], res["routes"][1]

    assert covered_rt["route_risk_label"] == "LOW"
    assert covered_rt["score_breakdown"]["score_type"] == "relative_heuristic_not_crash_probability"
    assert covered_rt["baseline_comparison"]["comparable"] is True
    assert covered_rt["baseline_comparison"]["delta_distance_m"] == 0.0

    # Unmapped route NEVER gets a neutral 50.0 or LOW label
    assert unmapped_rt["route_risk_label"] == "INSUFFICIENT_DATA"
    assert unmapped_rt["composite_risk_score"] is None
    assert unmapped_rt["outside_corridor_coverage"] is True

    # Sensitivity check: perturbing configurable route weights updates score breakdown deterministically
    monkeypatch.setenv("ROUTE_WEIGHT_AVG", "0.80")
    monkeypatch.setenv("ROUTE_WEIGHT_MAX", "0.20")
    get_settings.cache_clear()
    res_shifted = asyncio.run(opt.analyze_routes(mock_db, 12.90, 80.20, 12.90, 80.24, "car", ml_svc))
    assert res_shifted["routes"][0]["score_breakdown"]["weights"]["length_weighted_avg"] == pytest.approx(0.80)
    get_settings.cache_clear()
