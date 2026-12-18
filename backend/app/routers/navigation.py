"""Active GPS Journey Tracking, Lookahead Hazard Alerts, and Voice Cues (User-Scoped)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.app.db.mongo import get_database
from backend.app.security import get_current_user
from backend.app.services.geo_utils import find_docs_near_point, haversine_m

router = APIRouter(prefix="/navigation", tags=["Navigation & Live Alerts"])

ALERT_COOLDOWN_SECONDS = 90

VEHICLE_HAZARD_PRIORITY: Dict[str, set[str]] = {
    "two_wheeler": {"pothole", "loose_gravel", "oil_spill", "waterlogging", "poor_lighting", "dangerous_curve"},
    "car": {"flooding", "waterlogging", "fallen_tree", "road_obstruction", "dangerous_curve", "damaged_road"},
    "heavy_vehicle": {"road_obstruction", "fallen_tree", "flooding", "damaged_road", "dangerous_curve"},
}


class StartJourneyRequest(BaseModel):
    route_id: Optional[str] = None
    vehicle_category: Literal["two_wheeler", "car", "heavy_vehicle"] = "car"
    origin_lat: float = Field(..., ge=-90.0, le=90.0)
    origin_lon: float = Field(..., ge=-180.0, le=180.0)
    dest_name: Optional[str] = None


class LocationUpdateRequest(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    speed_kmh: float = Field(default=30.0, ge=0.0, le=200.0)
    heading_deg: Optional[float] = Field(default=None, ge=0.0, le=360.0)


def _format_voice_cue(hazard: Dict[str, Any], vehicle_category: str) -> str:
    cat = str(hazard.get("category", "hazard")).replace("_", " ")
    dist = int(round(float(hazard.get("distance_m", 0.0)) / 10.0) * 10)
    prefix = "Caution." if hazard.get("status") == "verified" else "Unverified report ahead."
    if vehicle_category == "two_wheeler" and hazard.get("category") in {"pothole", "loose_gravel", "oil_spill"}:
        return f"{prefix} {cat.title()} in {dist} meters. Two-wheelers reduce speed."
    if vehicle_category == "heavy_vehicle" and hazard.get("category") in {"road_obstruction", "dangerous_curve"}:
        return f"{prefix} {cat.title()} in {dist} meters. Heavy vehicles take caution."
    return f"{prefix} {cat.title()} reported {dist} meters ahead."


@router.post("/journeys/start", status_code=status.HTTP_201_CREATED)
async def start_journey(
    req: StartJourneyRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    journey_id = str(uuid.uuid4())
    doc = {
        "journey_id": journey_id,
        "user_id": user["user_id"],
        "route_id": req.route_id,
        "vehicle_category": req.vehicle_category,
        "dest_name": req.dest_name,
        "status": "active",
        "last_lat": req.origin_lat,
        "last_lon": req.origin_lon,
        "distance_traveled_m": 0.0,
        "alerts_triggered_count": 0,
        "hazards_passed_refs": [],
        "started_at": now,
        "ended_at": None,
    }
    await db["user_journeys"].insert_one(doc)
    out = {k: v for k, v in doc.items() if k != "_id"}
    out["started_at"] = now.isoformat()
    return out


@router.post("/journeys/{journey_id}/location")
async def update_journey_location(
    journey_id: str,
    req: LocationUpdateRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    journey = await db["user_journeys"].find_one({"journey_id": journey_id})
    if not journey:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Journey not found.")
    if journey.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to access this journey.")
    if journey.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Journey has already ended.")

    now = datetime.now(timezone.utc)
    step_dist = haversine_m(
        float(journey["last_lat"]),
        float(journey["last_lon"]),
        req.lat,
        req.lon,
    )
    total_dist = float(journey.get("distance_traveled_m", 0.0)) + step_dist

    # Dynamic warning distance scaled by speed (250m to 700m)
    lookahead_m = max(250.0, min(700.0, req.speed_kmh * 8.0))
    vehicle_cat = journey.get("vehicle_category", "car")

    nearby_hazards = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=req.lat,
        lon=req.lon,
        radius_m=lookahead_m,
        base_filter={"status": {"$in": ["verified", "pending"]}},
        limit=20,
    )

    # Prioritize verified hazards and vehicle-specific concerns
    priority_cats = VEHICLE_HAZARD_PRIORITY.get(vehicle_cat, set())
    nearby_hazards.sort(
        key=lambda h: (
            0 if h.get("status") == "verified" else 1,
            0 if h.get("category") in priority_cats else 1,
            float(h.get("distance_m", 9999.0)),
        )
    )

    # Also inspect approaching road segments for sharp curves, narrow bridges, or HGV prohibitions
    nearby_segments = await find_docs_near_point(
        db=db,
        collection_name="road_segments",
        geo_field="midpoint",
        lat=req.lat,
        lon=req.lon,
        radius_m=lookahead_m,
        limit=15,
    )
    segment_candidates: List[Dict[str, Any]] = []
    for seg in nearby_segments:
        dist_m = float(seg.get("distance_m", 999.0))
        dist_rounded = int(round(dist_m / 10.0) * 10)
        road_name = seg.get("name") or "road ahead"
        if vehicle_cat == "heavy_vehicle" and seg.get("hgv_allowed") is False:
            segment_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:HGV",
                    "category": "hgv_prohibited",
                    "is_verified": True,
                    "verification_status": "osm_verified",
                    "distance_m": dist_m,
                    "spoken_text": f"Warning. Heavy vehicles prohibited ahead on {road_name} in {dist_rounded} meters.",
                    "speed_advisory": "Advisory: Heavy vehicle restriction ahead; follow local detour signage.",
                }
            )
        elif vehicle_cat == "heavy_vehicle" and seg.get("is_bridge") and seg.get("width_m") is not None and float(seg["width_m"]) < 6.0:
            segment_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:BRIDGE",
                    "category": "narrow_bridge",
                    "is_verified": True,
                    "verification_status": "osm_verified",
                    "distance_m": dist_m,
                    "spoken_text": f"Caution. Narrow bridge approaching on {road_name} in {dist_rounded} meters. Heavy vehicles take caution.",
                    "speed_advisory": "Advisory: Slow before narrow bridge clearance.",
                }
            )
        elif seg.get("road_geometry") == "sharp_curve":
            segment_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:CURVE",
                    "category": "sharp_curve",
                    "is_verified": True,
                    "verification_status": "osm_geometry",
                    "distance_m": dist_m,
                    "spoken_text": f"Caution. Sharp curve ahead on {road_name} in {dist_rounded} meters.",
                    "speed_advisory": "Advisory: Moderate speed cautiously before sharp curve.",
                }
            )

    cooldown_cutoff = now - timedelta(seconds=ALERT_COOLDOWN_SECONDS)
    triggered_alerts: List[Dict[str, Any]] = []
    passed_refs = set(journey.get("hazards_passed_refs") or [])

    combined_candidates: List[Dict[str, Any]] = []
    for hz in nearby_hazards:
        combined_candidates.append(
            {
                "ref_id": hz["report_id"],
                "category": hz.get("category"),
                "is_verified": hz.get("status") == "verified",
                "verification_status": hz.get("status"),
                "distance_m": hz.get("distance_m"),
                "spoken_text": _format_voice_cue(hz, vehicle_cat),
                "speed_advisory": (
                    "Advisory: Reduce speed cautiously ahead; no verified legal speed limit implied."
                    if (hz.get("status") == "verified" or hz.get("category") in priority_cats)
                    else None
                ),
            }
        )
    combined_candidates.extend(segment_candidates)
    combined_candidates.sort(
        key=lambda c: (
            0 if c["is_verified"] else 1,
            float(c.get("distance_m") or 9999.0),
        )
    )

    for cand in combined_candidates:
        ref_id = cand["ref_id"]
        recent_notif = await db["notification_history"].find_one(
            {
                "user_id": user["user_id"],
                "journey_id": journey_id,
                "ref_id": ref_id,
            },
            sort=[("triggered_at", -1)],
        )
        if recent_notif:
            trig = recent_notif.get("triggered_at")
            if isinstance(trig, datetime):
                if trig.tzinfo is None:
                    trig = trig.replace(tzinfo=timezone.utc)
                if trig >= cooldown_cutoff:
                    continue

        alert_obj = {
            "alert_id": str(uuid.uuid4()),
            "ref_id": ref_id,
            "category": cand["category"],
            "verification_status": cand["verification_status"],
            "is_verified": cand["is_verified"],
            "distance_m": cand["distance_m"],
            "spoken_text": cand["spoken_text"],
            "speed_advisory": cand["speed_advisory"],
            "triggered_at_utc": now.isoformat(),
        }
        triggered_alerts.append(alert_obj)
        passed_refs.add(ref_id)

        await db["notification_history"].insert_one(
            {
                "notification_id": alert_obj["alert_id"],
                "user_id": user["user_id"],
                "journey_id": journey_id,
                "ref_id": ref_id,
                "alert_type": cand["category"],
                "spoken_text": cand["spoken_text"],
                "triggered_at": now,
            }
        )
        # Deliver at most 2 highest-priority voice alerts per GPS tick to avoid driver distraction
        if len(triggered_alerts) >= 2:
            break

    await db["user_journeys"].update_one(
        {"journey_id": journey_id},
        {
            "$set": {
                "last_lat": req.lat,
                "last_lon": req.lon,
                "distance_traveled_m": round(total_dist, 1),
                "hazards_passed_refs": list(passed_refs),
            },
            "$inc": {"alerts_triggered_count": len(triggered_alerts)},
        },
    )

    return {
        "journey_id": journey_id,
        "lookahead_m": round(lookahead_m, 1),
        "distance_traveled_m": round(total_dist, 1),
        "alerts_count": len(triggered_alerts),
        "alerts": triggered_alerts,
    }


@router.post("/journeys/{journey_id}/end")
async def end_journey(
    journey_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    journey = await db["user_journeys"].find_one({"journey_id": journey_id})
    if not journey:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Journey not found.")
    if journey.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to access this journey.")

    now = datetime.now(timezone.utc)
    started = journey.get("started_at")
    duration_s = 0.0
    if isinstance(started, datetime):
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        duration_s = max(0.0, (now - started).total_seconds())

    await db["user_journeys"].update_one(
        {"journey_id": journey_id},
        {"$set": {"status": "completed", "ended_at": now}},
    )

    return {
        "journey_id": journey_id,
        "status": "completed",
        "vehicle_category": journey.get("vehicle_category"),
        "dest_name": journey.get("dest_name"),
        "distance_traveled_m": journey.get("distance_traveled_m", 0.0),
        "duration_s": round(duration_s, 1),
        "alerts_triggered_count": journey.get("alerts_triggered_count", 0),
        "unique_hazards_encountered": len(journey.get("hazards_passed_refs") or []),
        "started_at_utc": started.isoformat() if isinstance(started, datetime) else started,
        "ended_at_utc": now.isoformat(),
    }


@router.get("/journeys/history")
async def get_my_journey_history(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    cursor = db["user_journeys"].find({"user_id": user["user_id"]}, {"_id": 0}).sort("started_at", -1).limit(50)
    items: List[Dict[str, Any]] = []
    async for doc in cursor:
        out = dict(doc)
        for k in ("started_at", "ended_at"):
            if isinstance(out.get(k), datetime):
                out[k] = out[k].isoformat()
        items.append(out)
    return {"count": len(items), "journeys": items}
