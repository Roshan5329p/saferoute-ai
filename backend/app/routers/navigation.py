"""Active GPS Journey Tracking, Route/Direction-Aware Lookahead Alerts, and Voice Cues."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.app.config import get_settings
from backend.app.db.mongo import get_database
from backend.app.schemas import ensure_utc
from backend.app.security import get_current_user
from backend.app.services.geo_utils import (
    angular_diff_deg,
    extract_point_lat_lon,
    find_docs_near_point,
    initial_bearing_deg,
    project_point_along_line_m,
    utm_epsg_for_lat_lon,
)

router = APIRouter(prefix="/navigation", tags=["Navigation & Live Alerts"])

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
    heading_accuracy_deg: Optional[float] = Field(default=None, ge=0.0, le=180.0)


def _format_voice_cue(hazard: Dict[str, Any], vehicle_category: str, direction_uncertain: bool) -> str:
    cat = str(hazard.get("category", "hazard")).replace("_", " ")
    dist = int(round(float(hazard.get("distance_m", 0.0)) / 10.0) * 10)
    prefix = "Caution." if hazard.get("status") == "verified" else "Unverified report nearby." if direction_uncertain else "Unverified report ahead."
    dir_word = "nearby" if direction_uncertain else "ahead"
    if vehicle_category == "two_wheeler" and hazard.get("category") in {"pothole", "loose_gravel", "oil_spill"}:
        return f"{prefix} {cat.title()} within {dist} meters {dir_word}. Two-wheelers reduce speed."
    if vehicle_category == "heavy_vehicle" and hazard.get("category") in {"road_obstruction", "dangerous_curve"}:
        return f"{prefix} {cat.title()} within {dist} meters {dir_word}. Heavy vehicles take caution."
    return f"{prefix} {cat.title()} reported {dist} meters {dir_word}."


def _evaluate_candidate_relevance(
    cand_lat: float,
    cand_lon: float,
    cand_oneway: Optional[str],
    cand_coords: Optional[List[List[float]]],
    req: LocationUpdateRequest,
    lookahead_m: float,
    route_coords: Optional[List[List[float]]],
    user_route_proj: Optional[Tuple[float, float, Optional[float]]],
    route_epsg: Optional[int],
    alert_route_corridor_m: float,
    heading_tolerance_deg: float,
) -> Optional[Dict[str, Any]]:
    """Filter candidate by active-route corridor + forward direction or heading cone."""
    # Mode 1: Active route geometry available and user is on-route
    if route_coords and user_route_proj is not None and route_epsg is not None:
        user_perp_m, user_s_m, route_tangent = user_route_proj
        if user_perp_m <= alert_route_corridor_m:
            # Project candidate onto active route
            cand_perp_m, cand_s_m, _ = project_point_along_line_m(cand_lat, cand_lon, route_coords, epsg=route_epsg)
            if cand_perp_m > alert_route_corridor_m:
                return None
            along_delta = cand_s_m - user_s_m
            # Allow slight -15m GPS jitter if right on top of candidate, otherwise strictly ahead up to lookahead_m
            if along_delta < -15.0 or along_delta > lookahead_m:
                return None
            effective_dist = max(0.0, along_delta)
            # Check one-way road segment against active route tangent if segment geometry exists
            if cand_oneway in {"yes", "-1"} and cand_coords and len(cand_coords) >= 2 and route_tangent is not None:
                c_bear = initial_bearing_deg(cand_coords[0][1], cand_coords[0][0], cand_coords[-1][1], cand_coords[-1][0])
                if cand_oneway == "-1":
                    c_bear = (c_bear + 180.0) % 360.0
                if angular_diff_deg(route_tangent, c_bear) > 85.0:
                    return None
            return {
                "alert_mode": "active_route_corridor",
                "direction_uncertain": False,
                "effective_distance_m": round(effective_dist, 1),
                "distance_along_route_m": round(effective_dist, 1),
            }

    # Mode 2: Reliable heading provided (no route or user off-route)
    has_reliable_heading = req.heading_deg is not None and (
        req.heading_accuracy_deg is None or req.heading_accuracy_deg <= 45.0
    )
    if has_reliable_heading and req.heading_deg is not None:
        bearing_to_cand = initial_bearing_deg(req.lat, req.lon, cand_lat, cand_lon)
        tol = heading_tolerance_deg + min(25.0, req.heading_accuracy_deg or 0.0)
        if angular_diff_deg(req.heading_deg, bearing_to_cand) > tol:
            return None
        # Reject opposite-direction one-way segments relative to user travel heading
        if cand_oneway in {"yes", "-1"} and cand_coords and len(cand_coords) >= 2:
            c_bear = initial_bearing_deg(cand_coords[0][1], cand_coords[0][0], cand_coords[-1][1], cand_coords[-1][0])
            if cand_oneway == "-1":
                c_bear = (c_bear + 180.0) % 360.0
            if angular_diff_deg(req.heading_deg, c_bear) > 85.0:
                return None
        return {
            "alert_mode": "heading_cone",
            "direction_uncertain": False,
            "effective_distance_m": None,
            "distance_along_route_m": None,
        }

    # Mode 3: Heading missing or unreliable & off-route -> degraded proximity mode with explicit uncertainty flag
    return {
        "alert_mode": "approximate_proximity_uncertain_heading",
        "direction_uncertain": True,
        "effective_distance_m": None,
        "distance_along_route_m": None,
    }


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
    settings = get_settings()
    journey = await db["user_journeys"].find_one({"journey_id": journey_id})
    if not journey:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Journey not found.")
    if journey.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to access this journey.")
    if journey.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Journey has already ended.")

    now = datetime.now(timezone.utc)
    from backend.app.services.geo_utils import geodesic_distance_m

    step_dist = geodesic_distance_m(
        float(journey["last_lat"]),
        float(journey["last_lon"]),
        req.lat,
        req.lon,
    )
    total_dist = float(journey.get("distance_traveled_m", 0.0)) + step_dist

    lookahead_m = max(
        settings.ALERT_MIN_LOOKAHEAD_M,
        min(settings.ALERT_MAX_LOOKAHEAD_M, req.speed_kmh * 8.0),
    )
    vehicle_cat = journey.get("vehicle_category", "car")

    # Resolve active route geometry if available
    route_coords: Optional[List[List[float]]] = None
    user_route_proj: Optional[Tuple[float, float, Optional[float]]] = None
    route_epsg: Optional[int] = None
    if journey.get("route_id"):
        rt_doc = await db["routes"].find_one({"route_id": journey["route_id"]}, {"geometry": 1, "_id": 0})
        coords = ((rt_doc or {}).get("geometry") or {}).get("coordinates") or []
        if len(coords) >= 2:
            route_coords = coords
            route_epsg = utm_epsg_for_lat_lon(req.lat, req.lon)
            user_route_proj = project_point_along_line_m(req.lat, req.lon, route_coords, epsg=route_epsg)

    nearby_hazards = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=req.lat,
        lon=req.lon,
        radius_m=lookahead_m + settings.ALERT_ROUTE_CORRIDOR_M,
        base_filter={"status": {"$in": ["verified", "pending"]}},
        limit=30,
    )

    priority_cats = VEHICLE_HAZARD_PRIORITY.get(vehicle_cat, set())
    combined_candidates: List[Dict[str, Any]] = []

    for hz in nearby_hazards:
        exp = ensure_utc(hz.get("expires_at"))
        if exp is not None and exp <= now:
            continue
        pt = extract_point_lat_lon(hz, "location")
        if pt is None:
            continue
        rel = _evaluate_candidate_relevance(
            cand_lat=pt[0],
            cand_lon=pt[1],
            cand_oneway=None,
            cand_coords=None,
            req=req,
            lookahead_m=lookahead_m,
            route_coords=route_coords,
            user_route_proj=user_route_proj,
            route_epsg=route_epsg,
            alert_route_corridor_m=settings.ALERT_ROUTE_CORRIDOR_M,
            heading_tolerance_deg=settings.ALERT_HEADING_TOLERANCE_DEG,
        )
        if rel is None:
            continue
        eff_dist = rel["effective_distance_m"] if rel["effective_distance_m"] is not None else float(hz.get("distance_m") or 0.0)
        if eff_dist > lookahead_m:
            continue
        hz_copy = dict(hz)
        hz_copy["distance_m"] = eff_dist
        combined_candidates.append(
            {
                "ref_id": hz["report_id"],
                "category": hz.get("category"),
                "is_verified": hz.get("status") == "verified",
                "verification_status": hz.get("status"),
                "distance_m": round(eff_dist, 1),
                "distance_along_route_m": rel["distance_along_route_m"],
                "alert_mode": rel["alert_mode"],
                "direction_uncertain": rel["direction_uncertain"],
                "spoken_text": _format_voice_cue(hz_copy, vehicle_cat, rel["direction_uncertain"]),
                "speed_advisory": (
                    "Advisory: Reduce speed cautiously ahead; no verified legal speed limit implied."
                    if (hz.get("status") == "verified" or hz.get("category") in priority_cats)
                    else None
                ),
            }
        )

    nearby_segments = await find_docs_near_point(
        db=db,
        collection_name="road_segments",
        geo_field="midpoint",
        lat=req.lat,
        lon=req.lon,
        radius_m=lookahead_m + settings.ALERT_ROUTE_CORRIDOR_M,
        limit=25,
    )
    for seg in nearby_segments:
        pt = extract_point_lat_lon(seg, "midpoint")
        if pt is None:
            continue
        seg_coords = (seg.get("geometry") or {}).get("coordinates") or None
        rel = _evaluate_candidate_relevance(
            cand_lat=pt[0],
            cand_lon=pt[1],
            cand_oneway=str(seg.get("oneway") or "no"),
            cand_coords=seg_coords,
            req=req,
            lookahead_m=lookahead_m,
            route_coords=route_coords,
            user_route_proj=user_route_proj,
            route_epsg=route_epsg,
            alert_route_corridor_m=settings.ALERT_ROUTE_CORRIDOR_M,
            heading_tolerance_deg=settings.ALERT_HEADING_TOLERANCE_DEG,
        )
        if rel is None:
            continue
        eff_dist = rel["effective_distance_m"] if rel["effective_distance_m"] is not None else float(seg.get("distance_m") or 999.0)
        if eff_dist > lookahead_m:
            continue
        dist_rounded = int(round(eff_dist / 10.0) * 10)
        road_name = seg.get("name") or "road ahead"
        dir_phrase = "nearby" if rel["direction_uncertain"] else "ahead"

        if vehicle_cat == "heavy_vehicle" and seg.get("hgv_allowed") is False:
            combined_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:HGV",
                    "category": "hgv_prohibited",
                    "is_verified": True,
                    "verification_status": "osm_verified",
                    "distance_m": round(eff_dist, 1),
                    "distance_along_route_m": rel["distance_along_route_m"],
                    "alert_mode": rel["alert_mode"],
                    "direction_uncertain": rel["direction_uncertain"],
                    "spoken_text": f"Warning. Heavy vehicles prohibited {dir_phrase} on {road_name} in {dist_rounded} meters.",
                    "speed_advisory": "Advisory: Heavy vehicle restriction ahead; follow local detour signage.",
                }
            )
        elif vehicle_cat == "heavy_vehicle" and seg.get("is_bridge") and seg.get("width_m") is not None and float(seg["width_m"]) < 6.0:
            combined_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:BRIDGE",
                    "category": "narrow_bridge",
                    "is_verified": True,
                    "verification_status": "osm_verified",
                    "distance_m": round(eff_dist, 1),
                    "distance_along_route_m": rel["distance_along_route_m"],
                    "alert_mode": rel["alert_mode"],
                    "direction_uncertain": rel["direction_uncertain"],
                    "spoken_text": f"Caution. Narrow bridge {dir_phrase} on {road_name} in {dist_rounded} meters. Heavy vehicles take caution.",
                    "speed_advisory": "Advisory: Slow before narrow bridge clearance.",
                }
            )
        elif seg.get("road_geometry") == "sharp_curve":
            combined_candidates.append(
                {
                    "ref_id": f"SEG:{seg['segment_id']}:CURVE",
                    "category": "sharp_curve",
                    "is_verified": True,
                    "verification_status": "osm_geometry",
                    "distance_m": round(eff_dist, 1),
                    "distance_along_route_m": rel["distance_along_route_m"],
                    "alert_mode": rel["alert_mode"],
                    "direction_uncertain": rel["direction_uncertain"],
                    "spoken_text": f"Caution. Sharp curve {dir_phrase} on {road_name} in {dist_rounded} meters.",
                    "speed_advisory": "Advisory: Moderate speed cautiously before sharp curve.",
                }
            )

    combined_candidates.sort(
        key=lambda c: (
            0 if c["is_verified"] else 1,
            0 if not c["direction_uncertain"] else 1,
            0 if c["category"] in priority_cats else 1,
            float(c.get("distance_m") or 9999.0),
        )
    )

    cooldown_cutoff = now - timedelta(seconds=settings.ALERT_COOLDOWN_SECONDS)
    triggered_alerts: List[Dict[str, Any]] = []
    passed_refs = set(journey.get("hazards_passed_refs") or [])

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
            trig = ensure_utc(recent_notif.get("triggered_at"))
            same_state = (
                recent_notif.get("verification_status") == cand["verification_status"]
                and recent_notif.get("alert_type") == cand["category"]
            )
            # Suppress duplicates inside cooldown UNLESS verification status or hazard severity materially escalated
            if trig is not None and trig >= cooldown_cutoff and same_state:
                continue

        alert_obj = {
            "alert_id": str(uuid.uuid4()),
            "ref_id": ref_id,
            "category": cand["category"],
            "verification_status": cand["verification_status"],
            "is_verified": cand["is_verified"],
            "distance_m": cand["distance_m"],
            "distance_along_route_m": cand["distance_along_route_m"],
            "alert_mode": cand["alert_mode"],
            "direction_uncertain": cand["direction_uncertain"],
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
                "verification_status": cand["verification_status"],
                "spoken_text": cand["spoken_text"],
                "triggered_at": now,
            }
        )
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

    eval_mode = (
        "active_route_corridor"
        if (user_route_proj is not None and user_route_proj[0] <= settings.ALERT_ROUTE_CORRIDOR_M)
        else (
            "heading_cone"
            if (req.heading_deg is not None and (req.heading_accuracy_deg is None or req.heading_accuracy_deg <= 45.0))
            else "approximate_proximity_uncertain_heading"
        )
    )

    return {
        "journey_id": journey_id,
        "lookahead_m": round(lookahead_m, 1),
        "alert_evaluation_mode": eval_mode,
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
    started = ensure_utc(journey.get("started_at"))
    duration_s = max(0.0, (now - started).total_seconds()) if started is not None else 0.0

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
        "started_at_utc": started.isoformat() if started else journey.get("started_at"),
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
