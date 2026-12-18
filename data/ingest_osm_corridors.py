"""Ingests real OpenStreetMap road networks for Tamil Nadu demo corridors via OSM 0.6 Map JSON API.

Corridors:
1. Chennai IIT Madras -> OMR / ECR -> Kelambakkam / Kovalam
2. GST Road (NH-45) Tambaram -> Chengalpattu
3. Chengapally -> Walayar (NH-544 Tamil Nadu, matching NHAI dataset corridor)

Outputs:
- data/processed/tamilnadu_road_segments.json
- data/processed/osm_manifest.json
"""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx

from backend.app.services.geometry_analyzer import parse_osm_way_to_segments

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "data" / "processed"
SEGMENTS_PATH = OUT_DIR / "tamilnadu_road_segments.json"
MANIFEST_PATH = OUT_DIR / "osm_manifest.json"

OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map"
ALLOWED_HIGHWAYS = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "unclassified",
}


def _grid_tiles(s: float, w: float, n: float, e: float, dlat: float, dlon: float) -> List[Tuple[float, float, float, float]]:
    tiles: List[Tuple[float, float, float, float]] = []
    lat = s
    while lat < n - 1e-6:
        next_lat = min(n, round(lat + dlat, 5))
        lon = w
        while lon < e - 1e-6:
            next_lon = min(e, round(lon + dlon, 5))
            tiles.append((round(lat, 5), round(lon, 5), next_lat, next_lon))
            lon = next_lon
        lat = next_lat
    return tiles


def _diagonal_tiles(
    lat_start: float,
    lon_start: float,
    lat_end: float,
    lon_end: float,
    steps: int,
    half_lat: float,
    half_lon: float,
) -> List[Tuple[float, float, float, float]]:
    tiles: List[Tuple[float, float, float, float]] = []
    for i in range(steps):
        t = i / max(1, steps - 1)
        clat = lat_start + t * (lat_end - lat_start)
        clon = lon_start + t * (lon_end - lon_start)
        tiles.append(
            (
                round(clat - half_lat, 5),
                round(clon - half_lon, 5),
                round(clat + half_lat, 5),
                round(clon + half_lon, 5),
            )
        )
    return tiles


CORRIDORS: List[Dict[str, Any]] = [
    {
        "name": "Chennai_OMR_ECR_Kelambakkam",
        "tiles": _grid_tiles(12.78, 80.21, 13.02, 80.26, dlat=0.04, dlon=0.025),
        "default_area_type": "urban",
    },
    {
        "name": "NH45_Tambaram_Chengalpattu",
        "tiles": _diagonal_tiles(12.93, 80.12, 12.69, 79.98, steps=6, half_lat=0.025, half_lon=0.025),
        "default_area_type": "rural",
    },
    {
        "name": "NH544_Chengapally_Walayar",
        "tiles": _diagonal_tiles(11.16, 77.26, 10.84, 76.84, steps=7, half_lat=0.032, half_lon=0.035),
        "default_area_type": "rural",
    },
]


def _fetch_tile(
    client: httpx.Client,
    tile: Tuple[float, float, float, float],
    depth: int = 0,
) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, Tuple[float, float]]]:
    s, w, n, e = tile
    url = f"{OSM_MAP_URL}?bbox={w},{s},{e},{n}"
    resp = client.get(url)
    if resp.status_code == 400 and depth < 3:
        # Exceeded 50k node limit: split into 2x2 sub-tiles
        mid_lat = round((s + n) / 2.0, 5)
        mid_lon = round((w + e) / 2.0, 5)
        sub_tiles = [
            (s, w, mid_lat, mid_lon),
            (s, mid_lon, mid_lat, e),
            (mid_lat, w, n, mid_lon),
            (mid_lat, mid_lon, n, e),
        ]
        ways_map: Dict[int, Dict[str, Any]] = {}
        nodes_map: Dict[int, Tuple[float, float]] = {}
        for st in sub_tiles:
            time.sleep(0.25)
            sw, sn = _fetch_tile(client, st, depth=depth + 1)
            ways_map.update(sw)
            nodes_map.update(sn)
        return ways_map, nodes_map

    resp.raise_for_status()
    data = resp.json()
    nodes_map = {}
    ways_map = {}
    for el in data.get("elements", []):
        if el.get("type") == "node":
            nodes_map[int(el["id"])] = (float(el["lat"]), float(el["lon"]))
        elif el.get("type") == "way":
            tags = el.get("tags") or {}
            if str(tags.get("highway") or "").lower() in ALLOWED_HIGHWAYS:
                ways_map[int(el["id"])] = el
    return ways_map, nodes_map


def ingest_corridors() -> Dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_segments: List[Dict[str, Any]] = []
    seen_segment_ids = set()
    corridor_stats: List[Dict[str, Any]] = []

    headers = {"User-Agent": "SafeRouteAI-OSM-Ingest/1.0", "Accept": "application/json"}
    with httpx.Client(headers=headers, timeout=30.0) as client:
        for corr in CORRIDORS:
            print(f"[OSM] Fetching {corr['name']} ({len(corr['tiles'])} tiles) ...")
            corr_ways: Dict[int, Dict[str, Any]] = {}
            corr_nodes: Dict[int, Tuple[float, float]] = {}
            for tile in corr["tiles"]:
                time.sleep(0.25)
                w_map, n_map = _fetch_tile(client, tile)
                corr_ways.update(w_map)
                corr_nodes.update(n_map)

            # Hydrate geometry onto ways from node coordinate dictionary
            hydrated_ways: List[Dict[str, Any]] = []
            node_degree: Counter[int] = Counter()
            for way in corr_ways.values():
                node_ids = [int(nid) for nid in (way.get("nodes") or [])]
                geom = []
                for nid in node_ids:
                    pt = corr_nodes.get(nid)
                    if pt is not None:
                        geom.append({"lat": pt[0], "lon": pt[1]})
                if len(geom) >= 2:
                    w_copy = dict(way)
                    w_copy["geometry"] = geom
                    hydrated_ways.append(w_copy)
                    for nid in node_ids:
                        node_degree[nid] += 1

            corr_seg_count = 0
            sharp_count = 0
            bridge_count = 0
            maxspeed_count = 0
            surface_count = 0

            for way in hydrated_ways:
                segs = parse_osm_way_to_segments(
                    way=way,
                    node_degree_map=node_degree,
                    corridor_name=corr["name"],
                    default_area_type=corr["default_area_type"],
                )
                for seg in segs:
                    sid = seg["segment_id"]
                    if sid in seen_segment_ids:
                        continue
                    seen_segment_ids.add(sid)
                    all_segments.append(seg)
                    corr_seg_count += 1
                    if seg["road_geometry"] == "sharp_curve":
                        sharp_count += 1
                    if seg["is_bridge"]:
                        bridge_count += 1
                    if seg["maxspeed_kmh"] is not None:
                        maxspeed_count += 1
                    if seg["surface"] is not None:
                        surface_count += 1

            print(
                f"[OK]  {corr['name']}: ways={len(hydrated_ways):,} -> segments={corr_seg_count:,} "
                f"(sharp_curves={sharp_count}, bridges={bridge_count}, maxspeed_tagged={maxspeed_count})"
            )
            corridor_stats.append(
                {
                    "name": corr["name"],
                    "tiles_count": len(corr["tiles"]),
                    "source_api": OSM_MAP_URL,
                    "raw_osm_ways": len(hydrated_ways),
                    "split_segments": corr_seg_count,
                    "sharp_curves": sharp_count,
                    "bridges": bridge_count,
                    "maxspeed_tagged_segments": maxspeed_count,
                    "surface_tagged_segments": surface_count,
                }
            )

    SEGMENTS_PATH.write_text(json.dumps(all_segments), encoding="utf-8")

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_segments": len(all_segments),
        "allowed_highways": sorted(ALLOWED_HIGHWAYS),
        "corridors": corridor_stats,
        "segments_file": str(SEGMENTS_PATH.relative_to(ROOT_DIR)).replace("\\", "/"),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[DONE] Saved {len(all_segments):,} total segments to {SEGMENTS_PATH}")
    return manifest


if __name__ == "__main__":
    ingest_corridors()
