"""Geospatial utilities supporting MongoDB 2dsphere queries and accurate distance checks."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from backend.app.db.mongo import is_mock_database

EARTH_RADIUS_M = 6371000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def extract_point_lat_lon(doc: Dict[str, Any], field: str = "location") -> Optional[Tuple[float, float]]:
    geom = doc.get(field)
    if not isinstance(geom, dict):
        return None
    coords = geom.get("coordinates")
    if isinstance(coords, (list, tuple)) and len(coords) >= 2:
        return float(coords[1]), float(coords[0])
    return None


async def find_docs_near_point(
    db: Any,
    collection_name: str,
    geo_field: str,
    lat: float,
    lon: float,
    radius_m: float,
    base_filter: Optional[Dict[str, Any]] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    query: Dict[str, Any] = dict(base_filter or {})
    if not is_mock_database(db):
        query[geo_field] = {
            "$geoWithin": {
                "$centerSphere": [[float(lon), float(lat)], float(radius_m) / EARTH_RADIUS_M]
            }
        }
        cursor = db[collection_name].find(query, {"_id": 0}).limit(limit * 2)
        docs = [doc async for doc in cursor]
    else:
        cursor = db[collection_name].find(query, {"_id": 0})
        docs = [doc async for doc in cursor]

    within: List[Dict[str, Any]] = []
    for doc in docs:
        pt = extract_point_lat_lon(doc, geo_field)
        if pt is None:
            continue
        dist = haversine_m(lat, lon, pt[0], pt[1])
        if dist <= radius_m:
            item = dict(doc)
            item["distance_m"] = round(dist, 1)
            within.append(item)

    within.sort(key=lambda d: d["distance_m"])
    return within[:limit]


async def find_segments_in_bbox(
    db: Any,
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    limit: int = 300,
) -> List[Dict[str, Any]]:
    if not is_mock_database(db):
        query = {
            "midpoint": {
                "$geoWithin": {
                    "$box": [[float(min_lon), float(min_lat)], [float(max_lon), float(max_lat)]]
                }
            }
        }
        cursor = db["road_segments"].find(query, {"_id": 0}).limit(limit)
        return [doc async for doc in cursor]

    cursor = db["road_segments"].find({}, {"_id": 0})
    results: List[Dict[str, Any]] = []
    for doc in [d async for d in cursor]:
        pt = extract_point_lat_lon(doc, "midpoint")
        if pt is None:
            continue
        p_lat, p_lon = pt
        if min_lat <= p_lat <= max_lat and min_lon <= p_lon <= max_lon:
            results.append(doc)
        if len(results) >= limit:
            break
    return results
