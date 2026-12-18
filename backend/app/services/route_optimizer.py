"""Risk-Aware Route Optimizer & Multi-Route Trade-Off Analyzer."""

from __future__ import annotations

import asyncio
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from shapely.geometry import LineString, Point

from backend.app.services.geo_utils import extract_point_lat_lon, find_segments_in_bbox, haversine_m
from backend.app.services.geometry_analyzer import compute_polyline_metrics, split_polyline_into_chunks
from backend.app.services.road_intelligence import RISK_COLOR_MAP, RoadIntelligenceEngine
from backend.app.services.routing_service import OSRM_BASE_URL, USER_AGENT, RoutingService
from backend.app.services.weather_service import WeatherService
from ml.src.inference import MLInferenceService

UNKNOWN_NEUTRAL_PENALTY = 50.0


class RouteOptimizer:
    def __init__(
        self,
        routing_service: Optional[RoutingService] = None,
        weather_service: Optional[WeatherService] = None,
        intelligence_engine: Optional[RoadIntelligenceEngine] = None,
    ) -> None:
        self.routing = routing_service or RoutingService()
        self.weather = weather_service or WeatherService()
        self.engine = intelligence_engine or RoadIntelligenceEngine()

    async def _fetch_via_alternative(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        via_lat: float,
        via_lon: float,
        vehicle_category: str,
    ) -> Optional[Dict[str, Any]]:
        url = (
            f"{OSRM_BASE_URL}/{origin_lon},{origin_lat};"
            f"{via_lon},{via_lat};{dest_lon},{dest_lat}"
        )
        params = {"overview": "full", "geometries": "geojson", "steps": "true"}
        try:
            async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=10.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
            if data.get("code") != "Ok" or not data.get("routes"):
                return None
            rt = data["routes"][0]
            steps = []
            for leg in rt.get("legs", []):
                for st in leg.get("steps", []):
                    maneuver = st.get("maneuver", {})
                    m_type = maneuver.get("type", "continue").replace("_", " ")
                    m_mod = maneuver.get("modifier", "")
                    road_name = st.get("name") or "unnamed road"
                    steps.append(
                        {
                            "instruction": f"{m_type.title()} {m_mod} onto {road_name}".strip(),
                            "distance_m": float(st.get("distance", 0.0)),
                            "duration_s": float(st.get("duration", 0.0)),
                            "name": road_name,
                            "location": maneuver.get("location"),
                        }
                    )
            return {
                "alternative_index": 99,
                "provider": "osrm_via_alternative",
                "hgv_restriction_check_required": vehicle_category == "heavy_vehicle",
                "distance_m": float(rt.get("distance", 0.0)),
                "duration_s": float(rt.get("duration", 0.0)),
                "geometry": rt.get("geometry"),
                "steps": steps,
            }
        except Exception:
            return None

    async def _get_candidate_routes(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_category: str,
        height_m: Optional[float],
        weight_tons: Optional[float],
        width_m: Optional[float],
    ) -> List[Dict[str, Any]]:
        routes = await self.routing.generate_routes(
            origin_lat=origin_lat,
            origin_lon=origin_lon,
            dest_lat=dest_lat,
            dest_lon=dest_lon,
            vehicle_category=vehicle_category,
            height_m=height_m,
            weight_tons=weight_tons,
            width_m=width_m,
        )
        # If provider returned only 1 route and trip > 3km, try perpendicular offset corridors for true alternatives
        straight_m = haversine_m(origin_lat, origin_lon, dest_lat, dest_lon)
        if len(routes) < 2 and straight_m > 3000.0:
            mid_lat = (origin_lat + dest_lat) / 2.0
            mid_lon = (origin_lon + dest_lon) / 2.0
            dlat = dest_lat - origin_lat
            dlon = dest_lon - origin_lon
            for sign in (1.0, -1.0):
                via_lat = mid_lat + sign * (-dlon) * 0.14
                via_lon = mid_lon + sign * dlat * 0.14
                alt = await self._fetch_via_alternative(
                    origin_lat, origin_lon, dest_lat, dest_lon, via_lat, via_lon, vehicle_category
                )
                if alt is not None:
                    routes.append(alt)

        # Deduplicate near-identical routes and reject >1.65x extreme detours
        min_dist = min(float(r["distance_m"]) for r in routes)
        unique_routes: List[Dict[str, Any]] = []
        for rt in routes:
            dist = float(rt["distance_m"])
            if dist > max(min_dist * 1.65, min_dist + 2000.0):
                continue
            coords = (rt.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            # Check distance + midpoint separation to avoid duplicate alternatives
            rt_mid = coords[len(coords) // 2]
            is_dup = False
            for ex in unique_routes:
                ex_coords = ex["geometry"]["coordinates"]
                ex_mid = ex_coords[len(ex_coords) // 2]
                mid_sep = haversine_m(rt_mid[1], rt_mid[0], ex_mid[1], ex_mid[0])
                if abs(dist - float(ex["distance_m"])) < 250.0 and mid_sep < 250.0:
                    is_dup = True
                    break
            if not is_dup:
                rt["alternative_index"] = len(unique_routes)
                unique_routes.append(rt)
            if len(unique_routes) >= 3:
                break

        return unique_routes or routes[:1]

    @staticmethod
    def _build_spatial_index_candidates(db_segments: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], LineString]]:
        indexed: List[Tuple[Dict[str, Any], LineString]] = []
        for seg in db_segments:
            coords = (seg.get("geometry") or {}).get("coordinates") or []
            if len(coords) >= 2:
                indexed.append((seg, LineString(coords)))
        return indexed

    @staticmethod
    def _match_slice_to_db_segment(
        slice_coords: List[List[float]],
        indexed_segments: List[Tuple[Dict[str, Any], LineString]],
    ) -> Optional[Dict[str, Any]]:
        if not indexed_segments or len(slice_coords) < 2:
            return None
        mid_pt = Point(slice_coords[len(slice_coords) // 2])
        best_seg: Optional[Dict[str, Any]] = None
        best_deg = 0.00045  # ~45-50m threshold
        for seg, line in indexed_segments:
            d = line.distance(mid_pt)
            if d < best_deg:
                best_deg = d
                best_seg = seg
        return best_seg

    async def analyze_single_route(
        self,
        db: Any,
        raw_route: Dict[str, Any],
        vehicle_category: str,
        ml_service: MLInferenceService,
        vehicle_specs: Optional[Dict[str, Optional[float]]] = None,
        now: Optional[datetime] = None,
        weather_cache: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        coords = (raw_route.get("geometry") or {}).get("coordinates") or []
        lons = [c[0] for c in coords]
        lats = [c[1] for c in coords]
        min_lon, max_lon = min(lons) - 0.005, max(lons) + 0.005
        min_lat, max_lat = min(lats) - 0.005, max(lats) + 0.005

        db_segments = await find_segments_in_bbox(db, min_lon, min_lat, max_lon, max_lat, limit=1500)
        indexed_segs = self._build_spatial_index_candidates(db_segments)

        # Preload active hazards inside route bbox once
        hazard_cursor = db["hazard_reports"].find({"status": {"$in": ["verified", "pending"]}}, {"_id": 0})
        bbox_hazards: List[Tuple[Dict[str, Any], float, float]] = []
        async for h in hazard_cursor:
            pt = extract_point_lat_lon(h, "location")
            if pt is None:
                continue
            h_lat, h_lon = pt
            if min_lat <= h_lat <= max_lat and min_lon <= h_lon <= max_lon:
                bbox_hazards.append((h, h_lat, h_lon))

        slices = split_polyline_into_chunks(coords, max_length_m=400.0)
        weather_cache_by_cell: Dict[str, Dict[str, Any]] = weather_cache if weather_cache is not None else {}

        # Pre-fetch unique weather cells concurrently so multi-km corridors don't stall on serial HTTP
        pending_cells: Dict[str, Tuple[float, float]] = {}
        for sl in slices:
            if len(sl) < 2:
                continue
            mid = sl[len(sl) // 2]
            ck = self.weather.cell_key(mid[1], mid[0])
            if ck not in weather_cache_by_cell and ck not in pending_cells:
                pending_cells[ck] = (mid[1], mid[0])
        if pending_cells:
            cell_keys = list(pending_cells.keys())
            fetched = await asyncio.gather(
                *(self.weather.get_weather(db, pending_cells[ck][0], pending_cells[ck][1]) for ck in cell_keys)
            )
            for ck, w_res in zip(cell_keys, fetched):
                weather_cache_by_cell[ck] = w_res

        assessed_segments: List[Dict[str, Any]] = []
        low_m = medium_m = high_m = unknown_m = 0.0
        high_seg_count = prohibited_count = verified_hz_count = pending_hz_count = 0
        seen_hz_ids = set()
        weighted_score_sum = 0.0
        total_slice_m = 0.0
        max_seg_score = 0.0

        for idx, sl in enumerate(slices):
            metrics = compute_polyline_metrics(sl)
            sl_len = float(metrics["length_m"])
            if sl_len <= 0.1:
                continue
            mid = sl[len(sl) // 2]
            cell_key = self.weather.cell_key(mid[1], mid[0])
            if cell_key not in weather_cache_by_cell:
                weather_cache_by_cell[cell_key] = await self.weather.get_weather(db, mid[1], mid[0])
            weather = weather_cache_by_cell[cell_key]

            matched_db = self._match_slice_to_db_segment(sl, indexed_segs)
            if matched_db is not None:
                seg_input = dict(matched_db)
                seg_input["geometry"] = {"type": "LineString", "coordinates": sl}
                seg_input["length_m"] = sl_len
            else:
                # Honest polyline-only slice when outside pre-ingested OSM corridors
                seg_input = {
                    "segment_id": f"ROUTE-SLICE-{idx:03d}",
                    "name": "Route Segment",
                    "highway_class": "unknown",
                    "area_type": None,
                    "road_feature": None,
                    "road_geometry": metrics["road_geometry"],
                    "surface": None,
                    "width_m": None,
                    "lit": None,
                    "is_bridge": False,
                    "maxspeed_kmh": None,
                    "hgv_allowed": True,
                    "length_m": sl_len,
                    "curvature_deg_per_km": metrics["curvature_deg_per_km"],
                    "min_curve_radius_m": metrics["min_curve_radius_m"],
                    "junction_density": 0.0,
                    "data_source": "route_polyline_geometry_only",
                    "geometry": {"type": "LineString", "coordinates": sl},
                    "midpoint": {"type": "Point", "coordinates": mid},
                }

            sl_line = LineString(sl)
            near_verified: List[Dict[str, Any]] = []
            near_pending: List[Dict[str, Any]] = []
            for hz, h_lat, h_lon in bbox_hazards:
                if sl_line.distance(Point(h_lon, h_lat)) <= 0.0011:  # ~120m
                    if hz.get("status") == "verified":
                        near_verified.append(hz)
                        if hz["report_id"] not in seen_hz_ids:
                            verified_hz_count += 1
                            seen_hz_ids.add(hz["report_id"])
                    else:
                        near_pending.append(hz)
                        if hz["report_id"] not in seen_hz_ids:
                            pending_hz_count += 1
                            seen_hz_ids.add(hz["report_id"])

            prof = self.engine.assess_segment(
                segment=seg_input,
                weather=weather,
                vehicle_category=vehicle_category,
                verified_hazards=near_verified,
                unverified_reports=near_pending,
                ml_service=ml_service,
                vehicle_specs=vehicle_specs,
                now=now,
            )

            tier = prof["final_risk_tier"]
            score = prof["risk_score"]
            if tier == "LOW":
                low_m += sl_len
            elif tier == "MEDIUM":
                medium_m += sl_len
            elif tier == "HIGH":
                high_m += sl_len
                high_seg_count += 1
            else:
                unknown_m += sl_len

            if prof["is_vehicle_prohibited"]:
                prohibited_count += 1

            eff_score = float(score) if score is not None else UNKNOWN_NEUTRAL_PENALTY
            weighted_score_sum += eff_score * sl_len
            total_slice_m += sl_len
            if score is not None and score > max_seg_score:
                max_seg_score = float(score)

            assessed_segments.append(
                {
                    "seq_order": idx,
                    "segment_id": seg_input["segment_id"],
                    "name": seg_input.get("name"),
                    "length_m": sl_len,
                    "final_risk_tier": tier,
                    "risk_color": RISK_COLOR_MAP[tier],
                    "risk_score": score,
                    "data_confidence": prof["data_confidence"],
                    "is_vehicle_prohibited": prof["is_vehicle_prohibited"],
                    "prohibition_reasons": prof["prohibition_reasons"],
                    "road_geometry": seg_input.get("road_geometry"),
                    "speed_advisory": prof["speed_advisory"],
                    "precautions": prof["contextual_assessment"]["recommended_precautions"],
                    "verified_hazards_count": len(near_verified),
                    "unverified_reports_count": len(near_pending),
                    "evidence_sources": prof["evidence_sources"],
                    "geometry": {"type": "LineString", "coordinates": sl},
                }
            )

        denom = max(total_slice_m, float(raw_route["distance_m"]), 1.0)
        length_weighted_avg = weighted_score_sum / denom
        # Anti-dilution composite score: peak risk & high-risk stretch count prevent hiding short danger
        composite_score = round(
            min(
                100.0,
                0.55 * length_weighted_avg
                + 0.30 * max_seg_score
                + 18.0 * min(1.0, high_seg_count / 3.0)
                + 25.0 * (high_m / denom),
            ),
            2,
        )

        known_m = low_m + medium_m + high_m
        known_coverage_pct = round((known_m / denom) * 100.0, 1)

        if prohibited_count > 0:
            route_risk_label = "PROHIBITED_OR_HIGH_RISK"
        elif composite_score >= 62.0 or high_seg_count >= 2:
            route_risk_label = "HIGH"
        elif composite_score >= 36.0 or high_seg_count == 1:
            route_risk_label = "MEDIUM"
        elif known_coverage_pct < 35.0:
            route_risk_label = "INSUFFICIENT_DATA"
        else:
            route_risk_label = "LOW"

        return {
            "route_id": str(uuid.uuid4()),
            "alternative_index": raw_route["alternative_index"],
            "provider": raw_route["provider"],
            "vehicle_category": vehicle_category,
            "vehicle_compatible": prohibited_count == 0,
            "distance_m": round(float(raw_route["distance_m"]), 1),
            "duration_s": round(float(raw_route["duration_s"]), 1),
            "route_risk_label": route_risk_label,
            "composite_risk_score": composite_score,
            "max_segment_risk_score": round(max_seg_score, 1),
            "known_coverage_pct": known_coverage_pct,
            "exposure_breakdown_m": {
                "low_risk_m": round(low_m, 1),
                "medium_risk_m": round(medium_m, 1),
                "high_risk_m": round(high_m, 1),
                "unknown_m": round(unknown_m, 1),
            },
            "high_risk_segment_count": high_seg_count,
            "prohibited_segments_count": prohibited_count,
            "verified_hazards_count": verified_hz_count,
            "unverified_reports_count": pending_hz_count,
            "geometry": raw_route["geometry"],
            "steps": raw_route["steps"],
            "segments": assessed_segments,
        }

    async def analyze_routes(
        self,
        db: Any,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_category: str,
        ml_service: MLInferenceService,
        vehicle_specs: Optional[Dict[str, Optional[float]]] = None,
    ) -> Dict[str, Any]:
        candidates = await self._get_candidate_routes(
            origin_lat=origin_lat,
            origin_lon=origin_lon,
            dest_lat=dest_lat,
            dest_lon=dest_lon,
            vehicle_category=vehicle_category,
            height_m=(vehicle_specs or {}).get("height_m"),
            weight_tons=(vehicle_specs or {}).get("weight_tons"),
            width_m=(vehicle_specs or {}).get("width_m"),
        )

        shared_weather_cache: Dict[str, Dict[str, Any]] = {}
        analyzed: List[Dict[str, Any]] = []
        for cand in candidates:
            analyzed.append(
                await self.analyze_single_route(
                    db=db,
                    raw_route=cand,
                    vehicle_category=vehicle_category,
                    ml_service=ml_service,
                    vehicle_specs=vehicle_specs,
                    weather_cache=shared_weather_cache,
                )
            )

        compatible = [r for r in analyzed if r["vehicle_compatible"]]
        if compatible:
            fastest = min(compatible, key=lambda r: r["duration_s"])
            practical = [
                r
                for r in compatible
                if r["duration_s"] <= max(fastest["duration_s"] * 1.40, fastest["duration_s"] + 300.0)
                and r["distance_m"] <= max(fastest["distance_m"] * 1.35, fastest["distance_m"] + 2000.0)
            ] or compatible
            recommended = min(
                practical,
                key=lambda r: (r["high_risk_segment_count"], r["composite_risk_score"], r["duration_s"]),
            )
            fastest_id = fastest["route_id"]
            recommended_id = recommended["route_id"]
        else:
            fastest = min(analyzed, key=lambda r: r["duration_s"])
            fastest_id = fastest["route_id"]
            recommended = None
            recommended_id = None

        # Honest Trade-off Explanation
        if recommended is None:
            tradeoff = (
                f"No fully compatible route found for {vehicle_category.replace('_', ' ')}: "
                "all candidate routes cross restricted or unsuitable road segments."
            )
        elif recommended["route_id"] == fastest["route_id"]:
            if recommended["known_coverage_pct"] < 50.0:
                tradeoff = (
                    f"Fastest compatible route ({recommended['distance_m']/1000:.1f} km, "
                    f"{recommended['duration_s']/60:.0f} min) is selected, though road-attribute coverage is "
                    f"{recommended['known_coverage_pct']}% — insufficient data to verify lower risk elsewhere."
                )
            else:
                tradeoff = (
                    f"Fastest compatible route ({recommended['distance_m']/1000:.1f} km, "
                    f"{recommended['duration_s']/60:.0f} min) also has the lowest estimated road risk "
                    f"(composite score {recommended['composite_risk_score']}/100, "
                    f"{recommended['high_risk_segment_count']} high-risk segment(s))."
                )
        else:
            extra_km = (recommended["distance_m"] - fastest["distance_m"]) / 1000.0
            extra_min = (recommended["duration_s"] - fastest["duration_s"]) / 60.0
            avoided_high_m = max(
                0.0,
                fastest["exposure_breakdown_m"]["high_risk_m"]
                - recommended["exposure_breakdown_m"]["high_risk_m"],
            )
            tradeoff = (
                f"Recommended route offers lower estimated risk (score {recommended['composite_risk_score']}/100 vs "
                f"{fastest['composite_risk_score']}/100 on fastest route), reducing high-risk exposure by "
                f"{avoided_high_m:.0f} m ({fastest['high_risk_segment_count']} -> "
                f"{recommended['high_risk_segment_count']} high-risk segments) for {extra_km:+.1f} km "
                f"({extra_min:+.0f} min)."
            )

        return {
            "vehicle_category": vehicle_category,
            "count": len(analyzed),
            "fastest_route_id": fastest_id,
            "recommended_route_id": recommended_id,
            "tradeoff_explanation": tradeoff,
            "routes": analyzed,
        }
