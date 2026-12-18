"""Road Geometry Intelligence & OSM Tag Parser for SafeRoute AI."""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from backend.app.services.geo_utils import haversine_m

_FLOAT_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _angle_diff_deg(b1: float, b2: float) -> float:
    diff = abs(b2 - b1) % 360.0
    return 360.0 - diff if diff > 180.0 else diff


def _to_local_meters(lon: float, lat: float, ref_lat: float) -> Tuple[float, float]:
    kx = 111320.0 * math.cos(math.radians(ref_lat))
    ky = 110540.0
    return lon * kx, lat * ky


def compute_polyline_metrics(coords: List[List[float]]) -> Dict[str, Any]:
    """Computes geodesic length, deflection curvature, max turn angle, and min curve radius."""
    if len(coords) < 2:
        return {
            "length_m": 0.0,
            "total_deflection_deg": 0.0,
            "curvature_deg_per_km": 0.0,
            "max_turn_angle_deg": 0.0,
            "min_curve_radius_m": None,
            "road_geometry": "straight",
        }

    total_len_m = 0.0
    for i in range(len(coords) - 1):
        total_len_m += haversine_m(coords[i][1], coords[i][0], coords[i + 1][1], coords[i + 1][0])

    # Filter micro-points < 8m apart for stable bearing/radius estimation
    filtered = [coords[0]]
    for pt in coords[1:-1]:
        if haversine_m(filtered[-1][1], filtered[-1][0], pt[1], pt[0]) >= 8.0:
            filtered.append(pt)
    if haversine_m(filtered[-1][1], filtered[-1][0], coords[-1][1], coords[-1][0]) >= 2.0 or len(filtered) == 1:
        filtered.append(coords[-1])

    bearings: List[float] = []
    for i in range(len(filtered) - 1):
        seg_d = haversine_m(filtered[i][1], filtered[i][0], filtered[i + 1][1], filtered[i + 1][0])
        if seg_d >= 4.0:
            bearings.append(_bearing_deg(filtered[i][1], filtered[i][0], filtered[i + 1][1], filtered[i + 1][0]))

    total_deflection = 0.0
    max_turn = 0.0
    for i in range(len(bearings) - 1):
        turn = _angle_diff_deg(bearings[i], bearings[i + 1])
        total_deflection += turn
        if turn > max_turn:
            max_turn = turn

    min_radius_m: Optional[float] = None
    if len(filtered) >= 3:
        ref_lat = filtered[0][1]
        for i in range(len(filtered) - 2):
            p1, p2, p3 = filtered[i], filtered[i + 1], filtered[i + 2]
            b1 = _bearing_deg(p1[1], p1[0], p2[1], p2[0])
            b2 = _bearing_deg(p2[1], p2[0], p3[1], p3[0])
            turn = _angle_diff_deg(b1, b2)
            if turn < 8.0:
                continue
            x1, y1 = _to_local_meters(p1[0], p1[1], ref_lat)
            x2, y2 = _to_local_meters(p2[0], p2[1], ref_lat)
            x3, y3 = _to_local_meters(p3[0], p3[1], ref_lat)
            a = math.hypot(x2 - x1, y2 - y1)
            b = math.hypot(x3 - x2, y3 - y2)
            c = math.hypot(x3 - x1, y3 - y1)
            twice_area = abs((x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1))
            if twice_area > 1.0 and a > 5.0 and b > 5.0 and c > 5.0:
                radius = (a * b * c) / (2.0 * twice_area)
                if min_radius_m is None or radius < min_radius_m:
                    min_radius_m = radius

    length_km = max(total_len_m / 1000.0, 0.05)
    curvature_deg_per_km = total_deflection / length_km

    if (min_radius_m is not None and min_radius_m < 120.0) or max_turn >= 35.0 or curvature_deg_per_km >= 180.0:
        road_geometry = "sharp_curve"
    elif max_turn >= 15.0 or curvature_deg_per_km >= 60.0:
        road_geometry = "slight_curve"
    else:
        road_geometry = "straight"

    return {
        "length_m": round(total_len_m, 1),
        "total_deflection_deg": round(total_deflection, 2),
        "curvature_deg_per_km": round(curvature_deg_per_km, 2),
        "max_turn_angle_deg": round(max_turn, 2),
        "min_curve_radius_m": round(min_radius_m, 1) if min_radius_m is not None else None,
        "road_geometry": road_geometry,
    }


def split_polyline_into_chunks(coords: List[List[float]], max_length_m: float = 500.0) -> List[List[List[float]]]:
    """Splits a [lon, lat] polyline into ordered chunks of at most max_length_m."""
    if len(coords) < 2:
        return [coords] if coords else []

    chunks: List[List[List[float]]] = []
    current_chunk: List[List[float]] = [coords[0]]
    current_len = 0.0

    for i in range(len(coords) - 1):
        p_start = coords[i]
        p_end = coords[i + 1]
        seg_len = haversine_m(p_start[1], p_start[0], p_end[1], p_end[0])
        if seg_len <= 0.1:
            continue

        remaining = seg_len
        cursor_pt = p_start
        while current_len + remaining > max_length_m:
            needed = max_length_m - current_len
            frac = max(0.0, min(1.0, needed / remaining))
            mid_lon = cursor_pt[0] + frac * (p_end[0] - cursor_pt[0])
            mid_lat = cursor_pt[1] + frac * (p_end[1] - cursor_pt[1])
            mid_pt = [round(mid_lon, 6), round(mid_lat, 6)]
            current_chunk.append(mid_pt)
            chunks.append(current_chunk)
            current_chunk = [mid_pt]
            current_len = 0.0
            cursor_pt = mid_pt
            remaining = haversine_m(cursor_pt[1], cursor_pt[0], p_end[1], p_end[0])
            if remaining <= 0.1:
                break

        if remaining > 0.1:
            current_chunk.append(p_end)
            current_len += remaining

    if len(current_chunk) >= 2:
        chunks.append(current_chunk)
    elif not chunks and len(coords) >= 2:
        chunks.append(coords)

    return chunks


def _parse_numeric_tag(val: Any, mph_to_kmh: bool = False) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().lower()
    m = _FLOAT_RE.search(s)
    if not m:
        return None
    num = float(m.group(1))
    if mph_to_kmh and "mph" in s:
        num *= 1.60934
    return round(num, 2)


def _derive_road_feature(tags: Dict[str, Any]) -> Optional[str]:
    lanes_val = _parse_numeric_tag(tags.get("lanes"))
    highway = str(tags.get("highway") or "").lower()
    oneway = str(tags.get("oneway") or "").lower() == "yes"
    dual = str(tags.get("dual_carriageway") or "").lower() == "yes"

    if lanes_val is not None:
        lanes = int(round(lanes_val))
        if lanes <= 1:
            return "single_lane"
        if lanes == 2:
            return "two_lane"
        if lanes >= 4 and (oneway or dual or highway in {"motorway", "trunk"}):
            return "four_plus_divided"
        return "three_plus_undivided"

    if highway in {"motorway", "motorway_link"}:
        return "four_plus_divided"
    return None


def _map_s19_road_meta(highway: str, oneway: bool) -> Tuple[str, str]:
    hw = highway.lower()
    if hw in {"motorway", "motorway_link"}:
        return ("dual_carriageway", "motorway")
    if hw in {"trunk", "trunk_link", "primary", "primary_link"}:
        return ("dual_carriageway" if oneway else "single_carriageway", "a_road")
    if hw in {"secondary", "secondary_link"}:
        return ("single_carriageway", "b_road")
    if hw in {"tertiary", "tertiary_link"}:
        return ("single_carriageway", "c_road")
    return ("single_carriageway", "unclassified")


def parse_osm_way_to_segments(
    way: Dict[str, Any],
    node_degree_map: Dict[int, int],
    corridor_name: str,
    default_area_type: str = "rural",
) -> List[Dict[str, Any]]:
    """Converts a raw Overpass JSON way element (with geometry) into <=500m segment docs."""
    tags = way.get("tags") or {}
    geom_nodes = way.get("geometry") or []
    node_ids = way.get("nodes") or []
    if len(geom_nodes) < 2:
        return []

    raw_coords = [[round(float(n["lon"]), 6), round(float(n["lat"]), 6)] for n in geom_nodes]
    chunks = split_polyline_into_chunks(raw_coords, max_length_m=500.0)

    way_id = int(way["id"])
    highway = str(tags.get("highway") or "unclassified").lower()
    name = tags.get("name") or tags.get("ref") or f"Unnamed {highway.replace('_', ' ').title()}"
    lanes_num = _parse_numeric_tag(tags.get("lanes"))
    lanes = int(round(lanes_num)) if lanes_num is not None else None
    road_feature = _derive_road_feature(tags)
    surface = str(tags.get("surface")).lower() if tags.get("surface") else None
    width_m = _parse_numeric_tag(tags.get("width"))
    lit_tag = str(tags.get("lit") or "").lower()
    lit = True if lit_tag == "yes" else (False if lit_tag == "no" else None)
    is_bridge = str(tags.get("bridge") or "").lower() in {"yes", "viaduct", "aqueduct", "boardwalk"}
    maxspeed_val = _parse_numeric_tag(tags.get("maxspeed"), mph_to_kmh=True)
    maxspeed_kmh = int(round(maxspeed_val)) if maxspeed_val is not None else None
    maxheight_m = _parse_numeric_tag(tags.get("maxheight"))
    maxweight_t = _parse_numeric_tag(tags.get("maxweight"))

    hgv_tag = str(tags.get("hgv") or "").lower()
    access_tag = str(tags.get("access") or "").lower()
    motor_tag = str(tags.get("motor_vehicle") or "").lower()
    motorcar_tag = str(tags.get("motorcar") or "").lower()
    motorcycle_tag = str(tags.get("motorcycle") or "").lower()
    non_motorized_hw = highway in {"footway", "cycleway", "path", "pedestrian", "steps", "bridleway"}
    closed_access = access_tag in {"no", "private", "closed"} or str(tags.get("construction") or "").lower() != ""
    motor_restricted = motor_tag in {"no", "private"} or closed_access or non_motorized_hw

    hgv_allowed = not (hgv_tag in {"no", "private"} or motor_restricted)
    car_allowed = not (motorcar_tag in {"no", "private"} or motor_restricted or highway == "track")
    two_wheeler_allowed = not (motorcycle_tag in {"no", "private"} or motor_restricted or highway in {"motorway", "motorway_link"})

    oneway_raw = str(tags.get("oneway") or "").lower()
    oneway_norm = "-1" if oneway_raw == "-1" else ("yes" if oneway_raw in {"yes", "true", "1"} else "no")
    oneway = oneway_norm in {"yes", "-1"}
    layer_num = _parse_numeric_tag(tags.get("layer"))
    layer = int(round(layer_num)) if layer_num is not None else 0
    is_tunnel = str(tags.get("tunnel") or "").lower() in {"yes", "building_passage", "avalanche_protector"}
    road_type_s19, road_class_s19 = _map_s19_road_meta(highway, oneway)

    # Honest area_type inference from corridor/highway metadata
    area_type = default_area_type
    if highway in {"residential", "living_street", "service"}:
        area_type = "urban"

    # Count degree >= 3 junction nodes on this way
    way_junction_nodes = sum(1 for nid in node_ids if node_degree_map.get(int(nid), 1) >= 3)
    total_way_len_km = max(compute_polyline_metrics(raw_coords)["length_m"] / 1000.0, 0.05)
    way_junction_density = round(way_junction_nodes / total_way_len_km, 2)

    missing_tags = [
        t for t in ("surface", "width", "lit", "maxspeed", "lanes") if not tags.get(t)
    ]

    docs: List[Dict[str, Any]] = []
    for idx, chunk in enumerate(chunks):
        metrics = compute_polyline_metrics(chunk)
        mid_idx = len(chunk) // 2
        midpoint = chunk[mid_idx]
        docs.append(
            {
                "segment_id": f"OSM-{way_id}-{idx:02d}",
                "osm_way_id": way_id,
                "corridor_name": corridor_name,
                "name": name,
                "highway_class": highway,
                "area_type": area_type,
                "road_feature": road_feature,
                "road_geometry": metrics["road_geometry"],
                "surface": surface,
                "width_m": width_m,
                "lanes": lanes,
                "lit": lit,
                "is_bridge": is_bridge,
                "is_tunnel": is_tunnel,
                "layer": layer,
                "oneway": oneway_norm,
                "access_tag": access_tag or None,
                "motor_vehicle_tag": motor_tag or None,
                "motorcycle_tag": motorcycle_tag or None,
                "hgv_tag": hgv_tag or None,
                "is_closed": closed_access,
                "maxspeed_kmh": maxspeed_kmh,
                "maxheight_m": maxheight_m,
                "maxweight_t": maxweight_t,
                "hgv_allowed": hgv_allowed,
                "car_allowed": car_allowed,
                "two_wheeler_allowed": two_wheeler_allowed,
                "length_m": metrics["length_m"],
                "curvature_deg_per_km": metrics["curvature_deg_per_km"],
                "max_turn_angle_deg": metrics["max_turn_angle_deg"],
                "min_curve_radius_m": metrics["min_curve_radius_m"],
                "junction_density": way_junction_density,
                "road_type_s19": road_type_s19,
                "road_class_s19": road_class_s19,
                "missing_osm_tags": missing_tags,
                "data_source": "openstreetmap_overpass",
                "geometry": {"type": "LineString", "coordinates": chunk},
                "midpoint": {"type": "Point", "coordinates": midpoint},
            }
        )
    return docs
