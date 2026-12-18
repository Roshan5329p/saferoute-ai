"""Road Segment Intelligence, Corridor Coverage, and Public Nearby Hazards endpoints."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.app.config import get_settings
from backend.app.db.mongo import get_database
from backend.app.schemas import ensure_utc, serialize_public_hazard
from backend.app.services.geo_utils import extract_point_lat_lon, find_docs_near_point, find_segments_in_bbox
from backend.app.services.road_intelligence import RoadIntelligenceEngine
from backend.app.services.weather_service import WeatherService
from ml.src.api import get_ml_service

router = APIRouter(prefix="/roads", tags=["Road Intelligence"])
_weather_svc = WeatherService()
_engine = RoadIntelligenceEngine()

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
OSM_MANIFEST_PATH = PROJECT_ROOT / "data" / "processed" / "osm_manifest.json"


def _serialize_dt_fields(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    for k, v in list(out.items()):
        if isinstance(v, datetime):
            out[k] = v.isoformat()
    return out


def _filter_active_hazards(items: List[Dict[str, Any]], now: datetime, include_expired: bool = False) -> List[Dict[str, Any]]:
    active: List[Dict[str, Any]] = []
    for h in items:
        exp = ensure_utc(h.get("expires_at"))
        if not include_expired and exp is not None and exp <= now:
            continue
        active.append(h)
    return active


@router.get("/coverage")
async def get_corridor_coverage(db: Any = Depends(get_database)) -> Dict[str, Any]:
    """Return pre-ingested Tamil Nadu corridor coverage metadata and live DB counts."""
    manifest: Dict[str, Any] = {}
    if OSM_MANIFEST_PATH.exists():
        manifest = json.loads(OSM_MANIFEST_PATH.read_text(encoding="utf-8"))
    db_segments = await db["road_segments"].count_documents({})
    return {
        "status": "ok",
        "coverage_region": "Tamil Nadu Selected Corridors (Chennai OMR/ECR, NH-45, NH-544)",
        "crs_policy": "WGS84 EPSG:4326 storage + local UTM projected metres for matching/buffers",
        "db_segments_count": db_segments,
        "manifest": manifest,
        "coverage_notice": (
            "Routes outside pre-ingested corridors fall back to polyline geometry only and report "
            "UNKNOWN / INSUFFICIENT_DATA rather than assuming LOW risk."
        ),
    }


@router.get("/segments")
async def get_road_segments(
    min_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    min_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    max_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    max_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    radius_m: float = Query(default=2000.0, ge=100.0, le=25000.0),
    limit: int = Query(default=200, ge=1, le=500),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    if None not in (min_lon, min_lat, max_lon, max_lat):
        docs = await find_segments_in_bbox(db, min_lon, min_lat, max_lon, max_lat, limit=limit)  # type: ignore[arg-type]
    elif lat is not None and lon is not None:
        docs = await find_docs_near_point(db, "road_segments", "midpoint", lat, lon, radius_m, limit=limit)
    else:
        cursor = db["road_segments"].find({}, {"_id": 0}).limit(limit)
        docs = [d async for d in cursor]

    features = [
        {
            "type": "Feature",
            "geometry": d.get("geometry"),
            "properties": _serialize_dt_fields({k: v for k, v in d.items() if k != "geometry"}),
        }
        for d in docs
    ]
    return {"type": "FeatureCollection", "count": len(features), "features": features}


@router.get("/segments/{segment_id}/profile")
async def get_segment_safety_profile(
    segment_id: str,
    vehicle_category: Literal["two_wheeler", "car", "heavy_vehicle"] = Query(default="car"),
    height_m: Optional[float] = Query(default=None, ge=0.5, le=6.0),
    weight_tons: Optional[float] = Query(default=None, ge=0.05, le=80.0),
    width_m: Optional[float] = Query(default=None, ge=0.4, le=4.0),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    seg = await db["road_segments"].find_one({"segment_id": segment_id}, {"_id": 0})
    if not seg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Road segment not found.")

    pt = extract_point_lat_lon(seg, "midpoint")
    if pt is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Segment missing midpoint geometry.")
    lat, lon = pt

    weather = await _weather_svc.get_weather(db=db, lat=lat, lon=lon)
    nearby_hazards = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=lat,
        lon=lon,
        radius_m=500.0,
        base_filter={"status": {"$in": ["verified", "pending"]}},
        limit=30,
    )
    active_hazards = _filter_active_hazards(nearby_hazards, now=now)
    verified_hazards = [h for h in active_hazards if h.get("status") == "verified"]
    unverified_reports = [h for h in active_hazards if h.get("status") == "pending"]

    return _engine.assess_segment(
        segment=seg,
        weather=weather,
        vehicle_category=vehicle_category,
        verified_hazards=verified_hazards,
        unverified_reports=unverified_reports,
        ml_service=get_ml_service(),
        vehicle_specs={"height_m": height_m, "weight_tons": weight_tons, "width_m": width_m},
        now=now,
    )


@router.get("/hazards/nearby")
async def get_nearby_hazards(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    radius_m: float = Query(default=2000.0, ge=50.0, le=25000.0),
    include_pending: bool = Query(default=True),
    include_expired: bool = Query(default=False),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    """Public nearby hazard feed — strictly returns allowlisted fields (never reporter PII/private notes)."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    statuses = ["verified", "pending"] if include_pending else ["verified"]
    items = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=lat,
        lon=lon,
        radius_m=radius_m,
        base_filter={"status": {"$in": statuses}},
        limit=100,
    )
    active_items = _filter_active_hazards(items, now=now, include_expired=include_expired)
    serialized = [
        serialize_public_hazard(h, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
        for h in active_items
    ]
    return {
        "scope": "public_allowlisted",
        "count": len(serialized),
        "verified_count": sum(1 for h in serialized if h.get("status") == "verified"),
        "pending_unverified_count": sum(1 for h in serialized if h.get("status") == "pending"),
        "hazards": serialized,
    }
