"""Maps, Geocoding, and Route Generation endpoints."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from backend.app.db.mongo import get_database
from backend.app.security import get_optional_user
from backend.app.services.geocoding_service import GeocodingService
from backend.app.services.route_optimizer import RouteOptimizer
from backend.app.services.routing_service import RoutingService
from ml.src.api import get_ml_service

logger = logging.getLogger("saferoute.maps")

router = APIRouter(prefix="/maps", tags=["Maps & Routing"])
_geocoder = GeocodingService()
_router_svc = RoutingService()
_optimizer = RouteOptimizer(routing_service=_router_svc)


class GenerateRouteRequest(BaseModel):
    origin_lat: float = Field(..., ge=-90.0, le=90.0)
    origin_lon: float = Field(..., ge=-180.0, le=180.0)
    dest_lat: float = Field(..., ge=-90.0, le=90.0)
    dest_lon: float = Field(..., ge=-180.0, le=180.0)
    vehicle_category: Literal["two_wheeler", "car", "heavy_vehicle"] = "car"
    height_m: Optional[float] = Field(default=None, ge=0.5, le=6.0)
    weight_tons: Optional[float] = Field(default=None, ge=0.05, le=80.0)
    width_m: Optional[float] = Field(default=None, ge=0.4, le=4.0)


@router.get("/search")
async def search_places(
    q: str = Query(..., min_length=2, max_length=160),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    limit: int = Query(6, ge=1, le=15),
) -> Dict[str, Any]:
    try:
        items = await _geocoder.search(query=q, lat=lat, lon=lon, limit=limit)
    except Exception:
        logger.exception("Geocoding search provider failure")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Geocoding search service is temporarily unavailable.",
        )
    return {"query": q, "count": len(items), "results": items}


@router.get("/reverse")
async def reverse_geocode(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
) -> Dict[str, Any]:
    try:
        return await _geocoder.reverse(lat=lat, lon=lon)
    except Exception:
        logger.exception("Reverse geocoding provider failure")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Reverse geocoding service is temporarily unavailable.",
        )


@router.post("/routes/generate")
async def generate_routes(
    req: GenerateRouteRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    try:
        raw_routes = await _router_svc.generate_routes(
            origin_lat=req.origin_lat,
            origin_lon=req.origin_lon,
            dest_lat=req.dest_lat,
            dest_lon=req.dest_lon,
            vehicle_category=req.vehicle_category,
            height_m=req.height_m,
            weight_tons=req.weight_tons,
            width_m=req.width_m,
        )
    except Exception:
        logger.exception("Routing provider failure during /routes/generate")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Routing provider is temporarily unavailable.",
        )

    now = datetime.now(timezone.utc)
    stored_routes: List[Dict[str, Any]] = []
    for rt in raw_routes:
        route_id = str(uuid.uuid4())
        doc = {
            "route_id": route_id,
            "user_id": user["user_id"] if user else None,
            "vehicle_category": req.vehicle_category,
            "origin": {"type": "Point", "coordinates": [req.origin_lon, req.origin_lat]},
            "destination": {"type": "Point", "coordinates": [req.dest_lon, req.dest_lat]},
            "alternative_index": rt["alternative_index"],
            "provider": rt["provider"],
            "hgv_restriction_check_required": rt["hgv_restriction_check_required"],
            "distance_m": rt["distance_m"],
            "duration_s": rt["duration_s"],
            "geometry": rt["geometry"],
            "steps": rt["steps"],
            "created_at": now,
        }
        await db["routes"].insert_one(doc)
        out = {k: v for k, v in doc.items() if k not in {"_id", "user_id"}}
        out["created_at"] = now.isoformat()
        stored_routes.append(out)

    return {
        "count": len(stored_routes),
        "vehicle_category": req.vehicle_category,
        "routes": stored_routes,
    }


@router.post("/routes/analyze")
async def analyze_routes(
    req: GenerateRouteRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    try:
        analysis = await _optimizer.analyze_routes(
            db=db,
            origin_lat=req.origin_lat,
            origin_lon=req.origin_lon,
            dest_lat=req.dest_lat,
            dest_lon=req.dest_lon,
            vehicle_category=req.vehicle_category,
            ml_service=get_ml_service(),
            vehicle_specs={
                "height_m": req.height_m,
                "weight_tons": req.weight_tons,
                "width_m": req.width_m,
            },
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Route analysis failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Route safety analysis service is temporarily unavailable.",
        )

    now = datetime.now(timezone.utc)
    for rt in analysis["routes"]:
        doc = {
            **rt,
            "user_id": user["user_id"] if user else None,
            "origin": {"type": "Point", "coordinates": [req.origin_lon, req.origin_lat]},
            "destination": {"type": "Point", "coordinates": [req.dest_lon, req.dest_lat]},
            "recommended_route_id": analysis["recommended_route_id"],
            "route_status": analysis["route_status"],
            "tradeoff_explanation": analysis["tradeoff_explanation"],
            "created_at": now,
        }
        await db["routes"].insert_one(doc)

    return analysis


@router.get("/routes/{route_id}/segments")
async def get_route_segments_geojson(route_id: str, db: Any = Depends(get_database)) -> Dict[str, Any]:
    doc = await db["routes"].find_one({"route_id": route_id}, {"_id": 0, "user_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found.")

    features = []
    for seg in doc.get("segments") or []:
        geom = seg.get("geometry")
        props = {k: v for k, v in seg.items() if k != "geometry"}
        features.append({"type": "Feature", "geometry": geom, "properties": props})

    return {
        "type": "FeatureCollection",
        "route_id": route_id,
        "count": len(features),
        "features": features,
    }


@router.get("/routes/{route_id}")
async def get_route(route_id: str, db: Any = Depends(get_database)) -> Dict[str, Any]:
    doc = await db["routes"].find_one({"route_id": route_id}, {"_id": 0, "user_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found.")
    if isinstance(doc.get("created_at"), datetime):
        doc["created_at"] = doc["created_at"].isoformat()
    return doc
