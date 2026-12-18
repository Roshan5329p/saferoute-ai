"""Risk-Aware Route Optimizer, Projected Map-Matcher & Hard-Constraint Filter."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from backend.app.config import get_settings
from backend.app.schemas import SUPPORTED_VEHICLES, ensure_utc
from backend.app.services.geo_utils import (
    bbox_pad_degrees,
    extract_point_lat_lon,
    find_segments_in_bbox,
    haversine_m,
    point_to_line_distance_m,
    slice_corridor_match_metrics,
)
from backend.app.services.geometry_analyzer import compute_polyline_metrics, split_polyline_into_chunks
from backend.app.services.road_intelligence import RISK_COLOR_MAP, RoadIntelligenceEngine
from backend.app.services.routing_service import OSRM_BASE_URL, USER_AGENT, RoutingService
from backend.app.services.weather_service import WeatherService
from ml.src.inference import MLInferenceService


def _score_candidate_match(
    metrics: Dict[str, Any],
    seg: Dict[str, Any],
    prev_way_id: Optional[int],
    max_corridor_m: float,
    max_heading_diff_deg: float,
) -> Tuple[bool, float]:
    """Return (is_eligible, composite_match_cost_lower_is_better)."""
    mean_d = float(metrics["mean_dist_m"])
    overlap = float(metrics["overlap_ratio"])
    oneway = str(seg.get("oneway") or "no").lower()
    heading_diff = float(metrics["heading_diff_deg"])

    if mean_d > max_corridor_m and overlap < 0.15:
        return False, 9999.0

    # Reject reverse direction against an explicit one-way street (e.g. wrong carriageway of divided highway)
    if oneway in {"yes", "-1"} and float(metrics["directed_heading_diff_deg"]) > max(75.0, max_heading_diff_deg + 25.0):
        return False, 9999.0

    if heading_diff > max_heading_diff_deg and overlap < 0.30:
        return False, 9999.0

    # Lower cost is better: normalized distance + heading alignment - overlap bonus + class/topology bonus
    dist_norm = min(2.0, mean_d / max(max_corridor_m, 1.0))
    head_norm = min(2.0, heading_diff / max(max_heading_diff_deg, 1.0))
    cost = 0.55 * dist_norm + 0.45 * head_norm - 0.35 * overlap

    # Slight preference for higher road classes (avoid jumping onto frontage/service tracks)
    hw = str(seg.get("highway_class") or "").lower()
    if hw in {"service", "track", "footway", "path"}:
        cost += 0.22
    # Grade-separation penalty if elevated/underground layer differs sharply on crossing
    if int(seg.get("layer") or 0) != 0 and overlap < 0.35:
        cost += 0.15
    # Topology continuity bonus if previous slice matched the same OSM way
    if prev_way_id is not None and seg.get("osm_way_id") == prev_way_id:
        cost -= 0.12

    return True, round(cost, 4)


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
        url = f"{OSRM_BASE_URL}/{origin_lon},{origin_lat};{via_lon},{via_lat};{dest_lon},{dest_lat}"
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

        min_dist = min(float(r["distance_m"]) for r in routes)
        unique_routes: List[Dict[str, Any]] = []
        for rt in routes:
            dist = float(rt["distance_m"])
            if dist > max(min_dist * 1.65, min_dist + 2000.0):
                continue
            coords = (rt.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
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
    def _build_spatial_index_candidates(db_segments: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], List[List[float]]]]:
        indexed: List[Tuple[Dict[str, Any], List[List[float]]]] = []
        for seg in db_segments:
            coords = (seg.get("geometry") or {}).get("coordinates") or []
            if len(coords) >= 2:
                indexed.append((seg, coords))
        return indexed

    @staticmethod
    def match_slice_to_db_segment(
        slice_coords: List[List[float]],
        indexed_segments: List[Tuple[Dict[str, Any], List[List[float]]]],
        prev_way_id: Optional[int] = None,
        max_corridor_m: float = 35.0,
        max_heading_diff_deg: float = 45.0,
        ambiguous_margin: float = 0.15,
    ) -> Tuple[Optional[Dict[str, Any]], str, Dict[str, Any]]:
        """Projected-UTM corridor + heading + one-way + layer map matcher with explicit ambiguity state."""
        if not indexed_segments or len(slice_coords) < 2:
            return None, "unmatched", {"reason": "no_candidates"}

        # Quick degree coarse prefilter (~300m in degrees) to skip far-away segments before UTM projection
        s_lons = [c[0] for c in slice_coords]
        s_lats = [c[1] for c in slice_coords]
        dlat_pad, dlon_pad = bbox_pad_degrees(sum(s_lats) / len(s_lats), max(250.0, max_corridor_m * 4.0))
        min_x, max_x = min(s_lons) - dlon_pad, max(s_lons) + dlon_pad
        min_y, max_y = min(s_lats) - dlat_pad, max(s_lats) + dlat_pad

        scored: List[Tuple[float, str, Dict[str, Any], Dict[str, Any]]] = []
        for seg, seg_coords in indexed_segments:
            seg_lons = [c[0] for c in seg_coords]
            seg_lats = [c[1] for c in seg_coords]
            if max(seg_lons) < min_x or min(seg_lons) > max_x or max(seg_lats) < min_y or min(seg_lats) > max_y:
                continue

            metrics = slice_corridor_match_metrics(
                slice_coords,
                seg_coords,
                oneway=str(seg.get("oneway") or "no"),
                corridor_m=max_corridor_m,
            )
            if metrics is None:
                continue

            ok, cost = _score_candidate_match(
                metrics=metrics,
                seg=seg,
                prev_way_id=prev_way_id,
                max_corridor_m=max_corridor_m,
                max_heading_diff_deg=max_heading_diff_deg,
            )
            if ok:
                # Deterministic tie-breaker on segment_id
                scored.append((cost, str(seg.get("segment_id", "")), seg, metrics))

        if not scored:
            return None, "unmatched", {"reason": "exceeded_corridor_or_direction_threshold"}

        scored.sort(key=lambda t: (t[0], t[1]))
        best_cost, _, best_seg, best_metrics = scored[0]

        if len(scored) > 1:
            second_cost, _, second_seg, _ = scored[1]
            # Ambiguous only when runner-up is a DIFFERENT way/class competing nearly identically
            diff_way = second_seg.get("osm_way_id") != best_seg.get("osm_way_id")
            if diff_way and (second_cost - best_cost) < ambiguous_margin:
                return None, "ambiguous", {
                    "candidate_ids": [best_seg.get("segment_id"), second_seg.get("segment_id")],
                    "cost_gap": round(second_cost - best_cost, 4),
                    "best_metrics": best_metrics,
                }

        return best_seg, "matched", best_metrics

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
        settings = get_settings()
        now = now or datetime.now(timezone.utc)
        coords = (raw_route.get("geometry") or {}).get("coordinates") or []
        lons = [c[0] for c in coords]
        lats = [c[1] for c in coords]
        ref_lat = sum(lats) / len(lats)
        dlat_pad, dlon_pad = bbox_pad_degrees(ref_lat, settings.BBOX_PAD_M)
        min_lon, max_lon = min(lons) - dlon_pad, max(lons) + dlon_pad
        min_lat, max_lat = min(lats) - dlat_pad, max(lats) + dlat_pad

        db_segments = await find_segments_in_bbox(db, min_lon, min_lat, max_lon, max_lat, limit=1500)
        indexed_segs = self._build_spatial_index_candidates(db_segments)

        # Preload active hazards inside route bbox once (exclude expired hazards)
        hazard_query: Dict[str, Any] = {
            "status": {"$in": ["verified", "pending"]},
            "location": {
                "$geoWithin": {
                    "$box": [[float(min_lon), float(min_lat)], [float(max_lon), float(max_lat)]]
                }
            },
        }
        bbox_hazards: List[Tuple[Dict[str, Any], float, float]] = []
        try:
            hazard_cursor = db["hazard_reports"].find(hazard_query, {"_id": 0})
            async for h in hazard_cursor:
                exp = ensure_utc(h.get("expires_at"))
                if exp is not None and exp <= now:
                    continue
                pt = extract_point_lat_lon(h, "location")
                if pt is not None:
                    bbox_hazards.append((h, pt[0], pt[1]))
        except Exception:
            # Fallback if mock engine doesn't support $box inside hazard query cleanly
            hazard_cursor = db["hazard_reports"].find({"status": {"$in": ["verified", "pending"]}}, {"_id": 0})
            async for h in hazard_cursor:
                exp = ensure_utc(h.get("expires_at"))
                if exp is not None and exp <= now:
                    continue
                pt = extract_point_lat_lon(h, "location")
                if pt is not None and min_lat <= pt[0] <= max_lat and min_lon <= pt[1] <= max_lon:
                    bbox_hazards.append((h, pt[0], pt[1]))

        slices = split_polyline_into_chunks(coords, max_length_m=settings.ROUTE_SLICE_MAX_LENGTH_M)
        weather_cache_by_cell: Dict[str, Dict[str, Any]] = weather_cache if weather_cache is not None else {}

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
        matched_m = ambiguous_m = unmatched_m = 0.0
        seen_hz_ids = set()
        weighted_known_score_sum = 0.0
        known_slice_m = 0.0
        total_slice_m = 0.0
        max_seg_score: Optional[float] = None
        prohibition_reasons_set: List[str] = []
        prev_way_id: Optional[int] = None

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

            matched_db, match_status, _match_meta = self.match_slice_to_db_segment(
                sl,
                indexed_segs,
                prev_way_id=prev_way_id,
                max_corridor_m=settings.MAP_MATCH_MAX_CORRIDOR_M,
                max_heading_diff_deg=settings.MAP_MATCH_MAX_HEADING_DIFF_DEG,
                ambiguous_margin=settings.MAP_MATCH_AMBIGUOUS_MARGIN,
            )

            if match_status == "matched" and matched_db is not None:
                matched_m += sl_len
                prev_way_id = matched_db.get("osm_way_id")
                seg_input = dict(matched_db)
                seg_input["geometry"] = {"type": "LineString", "coordinates": sl}
                seg_input["length_m"] = sl_len
            else:
                if match_status == "ambiguous":
                    ambiguous_m += sl_len
                else:
                    unmatched_m += sl_len
                prev_way_id = None
                seg_input = {
                    "segment_id": f"ROUTE-SLICE-{idx:03d}",
                    "name": "Ambiguous Road Slice" if match_status == "ambiguous" else "Unmapped Route Slice",
                    "highway_class": "unknown",
                    "area_type": None,
                    "road_feature": None,
                    "road_geometry": metrics["road_geometry"],
                    "surface": None,
                    "width_m": None,
                    "lit": None,
                    "is_bridge": False,
                    "maxspeed_kmh": None,
                    "hgv_allowed": None,
                    "car_allowed": None,
                    "two_wheeler_allowed": None,
                    "length_m": sl_len,
                    "curvature_deg_per_km": metrics["curvature_deg_per_km"],
                    "min_curve_radius_m": metrics["min_curve_radius_m"],
                    "junction_density": 0.0,
                    "data_source": (
                        "ambiguous_segment_match" if match_status == "ambiguous" else "route_polyline_geometry_only"
                    ),
                    "geometry": {"type": "LineString", "coordinates": sl},
                    "midpoint": {"type": "Point", "coordinates": mid},
                }

            near_verified: List[Dict[str, Any]] = []
            near_pending: List[Dict[str, Any]] = []
            for hz, h_lat, h_lon in bbox_hazards:
                if point_to_line_distance_m(h_lat, h_lon, sl) <= settings.HAZARD_CORRIDOR_M:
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
                map_match_status=match_status,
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
                for rsn in prof["prohibition_reasons"]:
                    if rsn not in prohibition_reasons_set:
                        prohibition_reasons_set.append(rsn)

            # Never assign a fake neutral score (50.0) to UNKNOWN segments
            if score is not None:
                weighted_known_score_sum += float(score) * sl_len
                known_slice_m += sl_len
                if max_seg_score is None or float(score) > max_seg_score:
                    max_seg_score = float(score)

            total_slice_m += sl_len

            assessed_segments.append(
                {
                    "seq_order": idx,
                    "segment_id": seg_input["segment_id"],
                    "name": seg_input.get("name"),
                    "length_m": sl_len,
                    "map_match_status": match_status,
                    "compatibility_status": prof["compatibility_status"],
                    "is_vehicle_prohibited": prof["is_vehicle_prohibited"],
                    "prohibition_reasons": prof["prohibition_reasons"],
                    "final_risk_tier": tier,
                    "risk_color": RISK_COLOR_MAP[tier],
                    "risk_score": score,
                    "data_state": prof["data_state"],
                    "data_confidence": prof["data_confidence"],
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
        known_m = low_m + medium_m + high_m
        known_coverage_pct = round((known_m / denom) * 100.0, 1)

        if known_slice_m > 0.0 and max_seg_score is not None:
            known_length_weighted_avg = weighted_known_score_sum / known_slice_m
            raw_known_score = round(
                min(
                    100.0,
                    settings.ROUTE_WEIGHT_AVG * known_length_weighted_avg
                    + settings.ROUTE_WEIGHT_MAX * max_seg_score
                    + settings.ROUTE_WEIGHT_HIGH_COUNT * min(1.0, high_seg_count / 3.0)
                    + settings.ROUTE_WEIGHT_HIGH_FRAC * (high_m / denom),
                ),
                2,
            )
        else:
            known_length_weighted_avg = None
            raw_known_score = None

        has_sufficient_coverage = known_coverage_pct >= settings.ROUTE_MIN_COVERAGE_PCT and raw_known_score is not None
        composite_score: Optional[float] = raw_known_score if has_sufficient_coverage else None

        if prohibited_count > 0 or vehicle_category not in SUPPORTED_VEHICLES:
            route_risk_label = "PROHIBITED"
        elif not has_sufficient_coverage:
            route_risk_label = "INSUFFICIENT_DATA"
        elif composite_score >= settings.ROUTE_HIGH_SCORE_THRESHOLD or high_seg_count >= 2:  # type: ignore[operator]
            route_risk_label = "HIGH"
        elif composite_score >= settings.ROUTE_MEDIUM_SCORE_THRESHOLD or high_seg_count == 1:  # type: ignore[operator]
            route_risk_label = "MEDIUM"
        else:
            route_risk_label = "LOW"

        is_compatible = prohibited_count == 0 and vehicle_category in SUPPORTED_VEHICLES

        score_breakdown = {
            "score_type": "relative_heuristic_not_crash_probability",
            "known_length_weighted_avg": round(known_length_weighted_avg, 2)
            if known_length_weighted_avg is not None
            else None,
            "max_segment_score": round(max_seg_score, 2) if max_seg_score is not None else None,
            "high_risk_segment_count": high_seg_count,
            "high_risk_distance_fraction": round(high_m / denom, 4),
            "known_only_heuristic_score": raw_known_score,
            "weights": {
                "length_weighted_avg": settings.ROUTE_WEIGHT_AVG,
                "max_segment_score": settings.ROUTE_WEIGHT_MAX,
                "high_risk_count_cap3": settings.ROUTE_WEIGHT_HIGH_COUNT,
                "high_risk_distance_fraction": settings.ROUTE_WEIGHT_HIGH_FRAC,
            },
            "units": {
                "score_scale": "0-100 heuristic index (null when coverage < min_coverage_pct)",
                "distances": "metres (projected local UTM CRS / WGS84 ellipsoid)",
                "min_coverage_pct": settings.ROUTE_MIN_COVERAGE_PCT,
            },
        }

        return {
            "route_id": str(uuid.uuid4()),
            "alternative_index": raw_route["alternative_index"],
            "provider": raw_route["provider"],
            "vehicle_category": vehicle_category,
            "compatibility_status": "COMPATIBLE" if is_compatible else "PROHIBITED",
            "vehicle_compatible": is_compatible,
            "prohibition_reasons": prohibition_reasons_set,
            "distance_m": round(float(raw_route["distance_m"]), 1),
            "duration_s": round(float(raw_route["duration_s"]), 1),
            "route_risk_label": route_risk_label,
            "composite_risk_score": composite_score,
            "max_segment_risk_score": round(max_seg_score, 1) if max_seg_score is not None else None,
            "known_coverage_pct": known_coverage_pct,
            "outside_corridor_coverage": known_coverage_pct < settings.ROUTE_MIN_COVERAGE_PCT,
            "coverage_summary": {
                "matched_m": round(matched_m, 1),
                "ambiguous_m": round(ambiguous_m, 1),
                "unmatched_m": round(unmatched_m, 1),
                "known_coverage_pct": known_coverage_pct,
            },
            "score_breakdown": score_breakdown,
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
            "assessed_at_utc": now.isoformat(),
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
        prohibited = [r for r in analyzed if not r["vehicle_compatible"]]

        # Shortest compliant baseline comparison (P1.2)
        shortest_compliant = min(compatible, key=lambda r: r["distance_m"]) if compatible else None
        for rt in analyzed:
            if not rt["vehicle_compatible"]:
                rt["baseline_comparison"] = {
                    "baseline_type": "shortest_compliant_route",
                    "comparable": False,
                    "reason": "Route violates vehicle/legal road constraints.",
                }
            elif shortest_compliant is not None:
                rt["baseline_comparison"] = {
                    "baseline_type": "shortest_compliant_route",
                    "baseline_route_id": shortest_compliant["route_id"],
                    "comparable": True,
                    "delta_distance_m": round(rt["distance_m"] - shortest_compliant["distance_m"], 1),
                    "delta_duration_s": round(rt["duration_s"] - shortest_compliant["duration_s"], 1),
                    "delta_high_risk_m": round(
                        rt["exposure_breakdown_m"]["high_risk_m"]
                        - shortest_compliant["exposure_breakdown_m"]["high_risk_m"],
                        1,
                    ),
                }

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
                key=lambda r: (
                    r["high_risk_segment_count"],
                    r["composite_risk_score"] if r["composite_risk_score"] is not None else 999.0,
                    r["duration_s"],
                ),
            )
            route_status = "COMPLIANT_ROUTES_AVAILABLE"
            fastest_id: Optional[str] = fastest["route_id"]
            recommended_id: Optional[str] = recommended["route_id"]
        else:
            route_status = "NO_COMPLIANT_ROUTE"
            fastest = None
            fastest_id = None
            recommended = None
            recommended_id = None

        prohibition_summary = []
        for p_rt in prohibited:
            for rsn in p_rt.get("prohibition_reasons", []):
                if rsn not in prohibition_summary:
                    prohibition_summary.append(rsn)

        if recommended is None:
            reasons_txt = " ".join(prohibition_summary[:3]) or "Restricted or incompatible road segments encountered."
            tradeoff = (
                f"NO COMPLIANT ROUTE for {vehicle_category.replace('_', ' ')}: "
                f"all {len(analyzed)} candidate route(s) cross prohibited or unsuitable segments. {reasons_txt}"
            )
        elif fastest is not None and recommended["route_id"] == fastest["route_id"]:
            if recommended["route_risk_label"] == "INSUFFICIENT_DATA":
                tradeoff = (
                    f"Fastest compliant route ({recommended['distance_m']/1000:.1f} km, "
                    f"{recommended['duration_s']/60:.0f} min) is shown, but attribute coverage is only "
                    f"{recommended['known_coverage_pct']}% — INSUFFICIENT DATA to verify relative risk."
                )
            else:
                tradeoff = (
                    f"Among {len(compatible)} compliant option(s), the fastest route ({recommended['distance_m']/1000:.1f} km, "
                    f"{recommended['duration_s']/60:.0f} min) also has the lowest estimated heuristic risk "
                    f"(score {recommended['composite_risk_score']}/100, {recommended['high_risk_segment_count']} high-risk segment(s))."
                )
        elif fastest is not None:
            extra_km = (recommended["distance_m"] - fastest["distance_m"]) / 1000.0
            extra_min = (recommended["duration_s"] - fastest["duration_s"]) / 60.0
            avoided_high_m = max(
                0.0,
                fastest["exposure_breakdown_m"]["high_risk_m"]
                - recommended["exposure_breakdown_m"]["high_risk_m"],
            )
            tradeoff = (
                f"Recommended compliant route offers lower estimated heuristic risk "
                f"(score {recommended['composite_risk_score']}/100 vs {fastest['composite_risk_score']}/100), "
                f"reducing high-risk exposure by {avoided_high_m:.0f} m ({fastest['high_risk_segment_count']} -> "
                f"{recommended['high_risk_segment_count']} high-risk segments) for {extra_km:+.1f} km ({extra_min:+.0f} min)."
            )

        return {
            "route_status": route_status,
            "vehicle_category": vehicle_category,
            "count": len(analyzed),
            "compliant_routes_count": len(compatible),
            "prohibited_routes_count": len(prohibited),
            "prohibition_summary": prohibition_summary,
            "fastest_route_id": fastest_id,
            "fastest_compliant_route_id": fastest_id,
            "recommended_route_id": recommended_id,
            "tradeoff_explanation": tradeoff,
            "routes": analyzed,
        }
