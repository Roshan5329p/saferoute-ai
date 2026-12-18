"""Geospatial utilities using WGS84 geodesic math and projected local UTM CRS (via pyproj).

CRS policy:
- Storage & API transport: WGS84 geographic coordinates (EPSG:4326, [lon, lat] GeoJSON).
- Planar distance, buffer, along-track projection, and Hausdorff overlap calculations:
  projected to the local WGS84 UTM zone (EPSG:326xx North / EPSG:327xx South),
  valid globally between 80°S and 84°N so all thresholds operate in physical metres.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from pyproj import Geod, Transformer
from shapely.geometry import LineString, Point

from backend.app.db.mongo import is_mock_database

EARTH_RADIUS_M = 6371000.0
_WGS84_GEOD = Geod(ellps="WGS84")


def utm_epsg_for_lat_lon(lat: float, lon: float) -> int:
    """Return appropriate WGS84 UTM zone EPSG code for (lat, lon) between 80S and 84N."""
    clamped_lon = ((lon + 180.0) % 360.0) - 180.0
    zone = max(1, min(60, int((clamped_lon + 180.0) // 6.0) + 1))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


@lru_cache(maxsize=64)
def _get_utm_transformer(epsg: int) -> Transformer:
    return Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)


def project_point_to_utm(lat: float, lon: float, epsg: Optional[int] = None) -> Tuple[float, float]:
    target_epsg = epsg or utm_epsg_for_lat_lon(lat, lon)
    x, y = _get_utm_transformer(target_epsg).transform(float(lon), float(lat))
    return float(x), float(y)


def project_coords_to_utm(coords: List[List[float]], epsg: Optional[int] = None) -> Tuple[int, List[Tuple[float, float]]]:
    if not coords:
        return 32644, []
    ref = coords[len(coords) // 2]
    target_epsg = epsg or utm_epsg_for_lat_lon(float(ref[1]), float(ref[0]))
    transformer = _get_utm_transformer(target_epsg)
    projected = [transformer.transform(float(c[0]), float(c[1])) for c in coords]
    return target_epsg, [(float(x), float(y)) for x, y in projected]


def geodesic_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """WGS84 ellipsoidal geodesic distance in metres."""
    _, _, dist = _WGS84_GEOD.inv(float(lon1), float(lat1), float(lon2), float(lat2))
    return float(dist)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle spherical distance in metres (fast approximation; WGS84 Geod used in geodesic_distance_m)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Forward azimuth in degrees [0, 360) on WGS84 ellipsoid."""
    if abs(lat1 - lat2) < 1e-10 and abs(lon1 - lon2) < 1e-10:
        return 0.0
    az12, _, _ = _WGS84_GEOD.inv(float(lon1), float(lat1), float(lon2), float(lat2))
    return (float(az12) + 360.0) % 360.0


def angular_diff_deg(b1: float, b2: float) -> float:
    """Smallest undirected angle difference [0, 180] degrees."""
    diff = abs(float(b2) - float(b1)) % 360.0
    return 360.0 - diff if diff > 180.0 else diff


def bbox_pad_degrees(lat: float, pad_m: float) -> Tuple[float, float]:
    """Convert a metre buffer around a latitude into (dlat_deg, dlon_deg)."""
    dlat = float(pad_m) / 111320.0
    cos_lat = max(0.1, abs(math.cos(math.radians(lat))))
    dlon = float(pad_m) / (111320.0 * cos_lat)
    return dlat, dlon


def point_to_line_distance_m(lat: float, lon: float, line_coords: List[List[float]]) -> float:
    """Minimum planar distance in metres from (lat, lon) to polyline in local UTM CRS."""
    if not line_coords:
        return float("inf")
    if len(line_coords) == 1:
        return geodesic_distance_m(lat, lon, float(line_coords[0][1]), float(line_coords[0][0]))
    epsg = utm_epsg_for_lat_lon(lat, lon)
    _, proj_line = project_coords_to_utm(line_coords, epsg=epsg)
    px, py = project_point_to_utm(lat, lon, epsg=epsg)
    return float(LineString(proj_line).distance(Point(px, py)))


def project_point_along_line_m(
    lat: float,
    lon: float,
    line_coords: List[List[float]],
    epsg: Optional[int] = None,
) -> Tuple[float, float, Optional[float]]:
    """Return (perpendicular_distance_m, distance_along_line_m, local_tangent_bearing_deg)."""
    if len(line_coords) < 2:
        return float("inf"), 0.0, None
    target_epsg = epsg or utm_epsg_for_lat_lon(lat, lon)
    _, proj_line = project_coords_to_utm(line_coords, epsg=target_epsg)
    ls = LineString(proj_line)
    if ls.length <= 0.1:
        return float("inf"), 0.0, None
    px, py = project_point_to_utm(lat, lon, epsg=target_epsg)
    pt = Point(px, py)
    perp_dist = float(ls.distance(pt))
    s_m = float(ls.project(pt))

    # Local forward tangent bearing along route at s_m
    delta = min(10.0, max(1.0, ls.length * 0.05))
    s0 = max(0.0, s_m - delta)
    s1 = min(ls.length, s_m + delta)
    if s1 - s0 < 0.5:
        p0 = ls.interpolate(0.0)
        p1 = ls.interpolate(ls.length)
    else:
        p0 = ls.interpolate(s0)
        p1 = ls.interpolate(s1)
    dx = p1.x - p0.x
    dy = p1.y - p0.y
    tangent = (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0 if (abs(dx) > 1e-6 or abs(dy) > 1e-6) else None
    return perp_dist, s_m, tangent


def polyline_metrics_utm(line_coords: List[List[float]], epsg: Optional[int] = None) -> Optional[LineString]:
    if len(line_coords) < 2:
        return None
    _, proj = project_coords_to_utm(line_coords, epsg=epsg)
    ls = LineString(proj)
    return ls if ls.length > 0.1 else None


def slice_corridor_match_metrics(
    slice_coords: List[List[float]],
    seg_coords: List[List[float]],
    oneway: Optional[str] = None,
    corridor_m: float = 35.0,
) -> Optional[Dict[str, Any]]:
    """Compute metre-accurate projected corridor overlap, distance, and heading alignment."""
    if len(slice_coords) < 2 or len(seg_coords) < 2:
        return None
    ref = slice_coords[len(slice_coords) // 2]
    epsg = utm_epsg_for_lat_lon(float(ref[1]), float(ref[0]))
    slice_ls = polyline_metrics_utm(slice_coords, epsg=epsg)
    seg_ls = polyline_metrics_utm(seg_coords, epsg=epsg)
    if slice_ls is None or seg_ls is None:
        return None

    # Distance from slice endpoints and midpoint to segment
    sample_fracs = (0.15, 0.5, 0.85)
    dists: List[float] = []
    heading_diffs: List[float] = []
    directed_heading_diffs: List[float] = []

    for frac in sample_fracs:
        sp = slice_ls.interpolate(frac, normalized=True)
        d = float(seg_ls.distance(sp))
        dists.append(d)

        # Compare local tangents
        s_seg = float(seg_ls.project(sp))
        d_sl = max(1.0, min(10.0, slice_ls.length * 0.1))
        sl_a = slice_ls.interpolate(max(0.0, frac * slice_ls.length - d_sl))
        sl_b = slice_ls.interpolate(min(slice_ls.length, frac * slice_ls.length + d_sl))
        sl_bear = (math.degrees(math.atan2(sl_b.x - sl_a.x, sl_b.y - sl_a.y)) + 360.0) % 360.0

        d_sg = max(1.0, min(10.0, seg_ls.length * 0.1))
        sg_a = seg_ls.interpolate(max(0.0, s_seg - d_sg))
        sg_b = seg_ls.interpolate(min(seg_ls.length, s_seg + d_sg))
        sg_bear = (math.degrees(math.atan2(sg_b.x - sg_a.x, sg_b.y - sg_a.y)) + 360.0) % 360.0
        if oneway == "-1":
            sg_bear = (sg_bear + 180.0) % 360.0

        dir_diff = angular_diff_deg(sl_bear, sg_bear)
        undir_diff = min(dir_diff, abs(180.0 - dir_diff))
        directed_heading_diffs.append(dir_diff)
        heading_diffs.append(dir_diff if oneway in {"yes", "-1", True} else undir_diff)

    mean_dist_m = sum(dists) / len(dists)
    max_dist_m = max(dists)
    mid_dist_m = dists[1]
    mean_heading_diff_deg = sum(heading_diffs) / len(heading_diffs)
    mean_directed_diff_deg = sum(directed_heading_diffs) / len(directed_heading_diffs)

    # Fraction of buffered segment overlapping slice buffer (corridor overlap ratio)
    seg_buf = seg_ls.buffer(corridor_m)
    overlap_ratio = float(slice_ls.intersection(seg_buf).length / max(slice_ls.length, 1.0))

    return {
        "mean_dist_m": round(mean_dist_m, 2),
        "mid_dist_m": round(mid_dist_m, 2),
        "max_dist_m": round(max_dist_m, 2),
        "heading_diff_deg": round(mean_heading_diff_deg, 2),
        "directed_heading_diff_deg": round(mean_directed_diff_deg, 2),
        "overlap_ratio": round(overlap_ratio, 3),
    }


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
        dist = geodesic_distance_m(lat, lon, pt[0], pt[1])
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
