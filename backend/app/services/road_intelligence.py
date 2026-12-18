"""Central Road Segment Intelligence Engine shared by Segment Profiles and Route Optimizer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.app.config import get_settings
from backend.app.schemas import (
    SUPPORTED_VEHICLES,
    compute_freshness_status,
    serialize_public_hazard,
)
from ml.src.inference import MLInferenceService, SegmentMLRequest

RISK_COLOR_MAP = {
    "LOW": "#16A34A",
    "MEDIUM": "#D97706",
    "HIGH": "#DC2626",
    "UNKNOWN": "#64748B",
}


class RoadIntelligenceEngine:
    """Combines advisory ML severity telemetry, deterministic OSM rules, weather, and hazards."""

    @staticmethod
    def _serialize_dt_fields(doc: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(doc)
        for k, v in list(out.items()):
            if isinstance(v, datetime):
                out[k] = v.isoformat()
        return out

    def assess_segment(
        self,
        segment: Dict[str, Any],
        weather: Dict[str, Any],
        vehicle_category: str,
        verified_hazards: List[Dict[str, Any]],
        unverified_reports: List[Dict[str, Any]],
        ml_service: MLInferenceService,
        vehicle_specs: Optional[Dict[str, Optional[float]]] = None,
        now: Optional[datetime] = None,
        map_match_status: str = "matched",
    ) -> Dict[str, Any]:
        settings = get_settings()
        now = now or datetime.now(timezone.utc)
        vehicle_specs = vehicle_specs or {}

        # Filter out expired hazards defensively so stale expired reports never skew assessment
        active_verified = [
            h
            for h in verified_hazards
            if compute_freshness_status(
                h.get("reported_at"), h.get("expires_at"), now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS
            )
            != "expired"
        ]
        active_pending = [
            h
            for h in unverified_reports
            if compute_freshness_status(
                h.get("reported_at"), h.get("expires_at"), now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS
            )
            != "expired"
        ]

        # 1. ML Layer (strictly pre-crash observable attributes; gated behind ML_SAFETY_SCORING_ENABLED)
        ml_vehicle = vehicle_category if vehicle_category in SUPPORTED_VEHICLES else "other"
        ml_req = SegmentMLRequest(
            segment_id=segment.get("segment_id"),
            vehicle_category=ml_vehicle,  # type: ignore[arg-type]
            area_type=segment.get("area_type"),
            road_feature=segment.get("road_feature"),
            road_geometry=segment.get("road_geometry"),
            weather=weather.get("canonical_weather") if weather.get("status") == "ok" else None,
            road_surface=weather.get("road_surface") if weather.get("status") == "ok" else segment.get("surface"),
            light_condition=weather.get("light_condition") if weather.get("status") == "ok" else None,
            speed_limit_kmh=segment.get("maxspeed_kmh"),
            hour=now.hour,
            day_of_week=now.isoweekday(),
            is_junction=bool((segment.get("junction_density") or 0) > 0),
            road_type=segment.get("road_type_s19"),
            first_road_class=segment.get("road_class_s19"),
        )
        ml_pred = ml_service.predict(ml_req)
        ml_enabled = bool(settings.ML_SAFETY_SCORING_ENABLED)

        # 2. Hard Vehicle Compatibility & Legal Restrictions (separate from heuristic risk score)
        adjustments: List[Dict[str, str]] = []
        precautions: List[str] = []
        prohibition_reasons: List[str] = []
        is_vehicle_prohibited = False
        compatibility_status = "COMPATIBLE"

        highway_class = str(segment.get("highway_class") or "unknown").lower()
        road_geom = (segment.get("road_geometry") or "").lower()
        surface = (segment.get("surface") or "").lower()
        lit = segment.get("lit")
        is_bridge = bool(segment.get("is_bridge"))
        width_m = segment.get("width_m")
        maxheight_m = segment.get("maxheight_m")
        maxweight_t = segment.get("maxweight_t")
        maxspeed_kmh = segment.get("maxspeed_kmh")
        is_closed = bool(segment.get("is_closed"))
        access_tag = str(segment.get("access_tag") or "").lower()
        motor_tag = str(segment.get("motor_vehicle_tag") or "").lower()
        hgv_allowed = segment.get("hgv_allowed")
        car_allowed = segment.get("car_allowed")
        two_wheeler_allowed = segment.get("two_wheeler_allowed")
        curvature = float(segment.get("curvature_deg_per_km") or 0.0)
        min_radius_m = segment.get("min_curve_radius_m")
        junction_density = float(segment.get("junction_density") or 0.0)
        area_type = (segment.get("area_type") or "").lower()

        is_weather_ok = weather.get("status") == "ok"
        is_wet = is_weather_ok and weather.get("road_surface") == "wet"
        is_fog = is_weather_ok and (
            weather.get("canonical_weather") == "mist_fog"
            or (weather.get("visibility_m") is not None and float(weather["visibility_m"]) < 1000.0)
        )
        is_dark = is_weather_ok and (not weather.get("is_day", True))

        non_motorized_hw = highway_class in {"footway", "cycleway", "path", "pedestrian", "steps", "bridleway"}

        if vehicle_category not in SUPPORTED_VEHICLES:
            is_vehicle_prohibited = True
            prohibition_reasons.append(f"Unsupported or unknown vehicle profile '{vehicle_category}' cannot be cleared.")
        else:
            if is_closed or access_tag in {"no", "private", "closed"}:
                is_vehicle_prohibited = True
                prohibition_reasons.append(f"Road closed or restricted (access={access_tag or 'closed'}).")
            if motor_tag in {"no", "private"} or non_motorized_hw:
                is_vehicle_prohibited = True
                prohibition_reasons.append(
                    f"Motor vehicles prohibited on {highway_class.replace('_', ' ')} facility."
                )

            if vehicle_category == "two_wheeler":
                if two_wheeler_allowed is False:
                    is_vehicle_prohibited = True
                    prohibition_reasons.append("Two-wheelers prohibited per OSM motorcycle/motorway restriction.")
                elif highway_class in {"motorway", "motorway_link"}:
                    is_vehicle_prohibited = True
                    prohibition_reasons.append("Two-wheelers prohibited on access-controlled motorways.")
            elif vehicle_category == "car":
                if car_allowed is False:
                    is_vehicle_prohibited = True
                    prohibition_reasons.append("Passenger cars prohibited per OSM motorcar/access restriction.")
            elif vehicle_category == "heavy_vehicle":
                if hgv_allowed is False:
                    is_vehicle_prohibited = True
                    prohibition_reasons.append("Heavy vehicles prohibited per OSM access/hgv tags.")
                h_spec = vehicle_specs.get("height_m")
                if maxheight_m is not None and h_spec is not None:
                    if float(h_spec) > float(maxheight_m):
                        is_vehicle_prohibited = True
                        prohibition_reasons.append(
                            f"Vehicle height ({h_spec}m) exceeds maxheight ({maxheight_m}m)."
                        )
                w_spec = vehicle_specs.get("weight_tons")
                if maxweight_t is not None and w_spec is not None:
                    if float(w_spec) > float(maxweight_t):
                        is_vehicle_prohibited = True
                        prohibition_reasons.append(
                            f"Vehicle weight ({w_spec}t) exceeds maxweight ({maxweight_t}t)."
                        )
                wid_spec = vehicle_specs.get("width_m")
                if width_m is not None and wid_spec is not None:
                    if float(wid_spec) > float(width_m):
                        is_vehicle_prohibited = True
                        prohibition_reasons.append(
                            f"Vehicle width ({wid_spec}m) exceeds road width ({width_m}m)."
                        )
                if is_bridge and width_m is not None and float(width_m) < 5.5:
                    is_vehicle_prohibited = True
                    prohibition_reasons.append(
                        f"Narrow bridge clearance ({width_m}m) unsuitable for heavy vehicles."
                    )

        if is_vehicle_prohibited:
            compatibility_status = "PROHIBITED"
            precautions.append(
                f"Prohibited or unsuitable for {vehicle_category.replace('_', ' ')} — use a compliant corridor."
            )
        elif map_match_status == "unmatched" or (highway_class == "unknown" and segment.get("data_source") == "route_polyline_geometry_only"):
            compatibility_status = "UNKNOWN_COMPATIBILITY"

        if vehicle_category == "heavy_vehicle" and min_radius_m is not None and float(min_radius_m) < 80.0:
            adjustments.append(
                {
                    "rule": "TIGHT_CURVE_HGV",
                    "detail": f"Tight turning radius (~{min_radius_m}m) raises rollover/off-tracking risk for heavy vehicles.",
                }
            )
            precautions.append("Heavy vehicles: slow well before curve entry and watch trailer tracking.")

        # 3. Deterministic Geometry, Weather & Hazard Rules (never mark prohibited edges as safe)
        if road_geom == "sharp_curve":
            if is_wet:
                adjustments.append(
                    {
                        "rule": "SHARP_CURVE_WET",
                        "detail": "Sharp curve combined with wet pavement reduces tire friction and braking margin.",
                    }
                )
                precautions.append("Reduce speed smoothly before the curve; wet pavement increases stopping distance.")
            elif area_type == "rural" or curvature >= 180.0:
                adjustments.append(
                    {
                        "rule": "SHARP_HIGHWAY_CURVE",
                        "detail": f"Sharp road curvature (min radius ~{min_radius_m or 'N/A'}m) requires speed moderation.",
                    }
                )
                precautions.append("Caution: sharp bend ahead — moderate approach speed.")

        if road_geom == "slight_curve" and is_wet:
            adjustments.append(
                {
                    "rule": "CURVE_WET_SURFACE",
                    "detail": "Curved alignment combined with wet road surface.",
                }
            )
            precautions.append("Maintain smooth steering and extra braking margin on wet curve.")

        if is_fog or (is_dark and lit is False):
            adjustments.append(
                {
                    "rule": "LOW_VISIBILITY_LIGHTING",
                    "detail": "Reduced visibility due to fog/mist or unlit night-time roadway.",
                }
            )
            precautions.append("Use low-beam headlights and increase following distance in low visibility.")

        if junction_density >= 4.0:
            adjustments.append(
                {
                    "rule": "HIGH_JUNCTION_DENSITY",
                    "detail": f"Elevated intersection density ({junction_density}/km) increases cross-traffic conflict points.",
                }
            )
            precautions.append("Watch for merging/crossing rural traffic at frequent junctions.")

        if vehicle_category == "two_wheeler":
            if surface in {"gravel", "unpaved", "dirt", "sand", "cobblestone", "mud"}:
                adjustments.append(
                    {
                        "rule": "TWO_WHEELER_LOOSE_SURFACE",
                        "detail": f"Loose/unpaved surface ({surface}) compromises two-wheeler traction.",
                    }
                )
                precautions.append("Two-wheelers: avoid sudden front braking or sharp lean angles on loose surface.")
            if any(h.get("category") in {"pothole", "loose_gravel", "oil_spill", "waterlogging"} for h in active_verified):
                adjustments.append(
                    {
                        "rule": "TWO_WHEELER_SURFACE_HAZARD",
                        "detail": "Verified surface hazard (pothole/gravel/oil/waterlogging) poses acute stability risk for two-wheelers.",
                    }
                )
                precautions.append("Two-wheelers: scan pavement ahead and slow down near verified surface hazards.")

        if vehicle_category == "car":
            if width_m is not None and float(width_m) < 5.0:
                adjustments.append(
                    {
                        "rule": "NARROW_CARRIAGEWAY",
                        "detail": f"Narrow road width (~{width_m}m) leaves limited passing clearance.",
                    }
                )
                precautions.append("Narrow roadway — slow when passing oncoming traffic.")
            if any(h.get("category") in {"flooding", "waterlogging"} for h in active_verified):
                adjustments.append(
                    {
                        "rule": "CAR_FLOOD_WATERLOGGING",
                        "detail": "Verified flooding/waterlogging reported on segment.",
                    }
                )
                precautions.append("Avoid driving through standing water of unknown depth.")

        if active_verified and not any(a["rule"].endswith("HAZARD") for a in adjustments):
            precautions.append(f"{len(active_verified)} verified community hazard(s) active on/near this segment.")

        # 4. Qualitative Speed Advisory (NEVER invent legal speed limits)
        if maxspeed_kmh is not None:
            speed_advisory = {
                "tagged_osm_maxspeed_kmh": int(maxspeed_kmh),
                "source": "osm_maxspeed_tag",
                "advisory_text": (
                    f"OSM-tagged speed reference: {int(maxspeed_kmh)} km/h (always obey posted local signage). "
                    + ("Reduce speed below posted reference for road/weather hazards." if adjustments or active_verified else "")
                ).strip(),
            }
        else:
            speed_advisory = {
                "tagged_osm_maxspeed_kmh": None,
                "source": "none_available",
                "advisory_text": (
                    "No verified legal speed limit in dataset. "
                    + (
                        "Adopt a cautious, reduced pace for current curve/weather/hazard conditions."
                        if (adjustments or active_verified)
                        else "Maintain safe rural/highway speed suited to visibility and stopping distance."
                    )
                ),
            }

        # 5. Heuristic Risk Score & Explicit Data State (kept separate from prohibition & gated ML)
        observable_road_attrs = sum(
            1
            for v in (
                segment.get("area_type"),
                segment.get("road_feature"),
                segment.get("road_geometry"),
                segment.get("surface"),
                segment.get("width_m"),
            )
            if v is not None
        )

        # Do NOT assign a confident LOW score when map matching was ambiguous
        is_ambiguous_match = map_match_status == "ambiguous"

        rule_delta = min(38.0, len(adjustments) * 14.0)
        hazard_delta = min(30.0, len(active_verified) * 16.0)
        geometry_base = 34.0 if road_geom == "sharp_curve" else (24.0 if road_geom == "slight_curve" else 18.0)

        risk_score: Optional[float] = None
        if ml_enabled and ml_pred.status == "OK" and not is_ambiguous_match:
            ml_base_scores = {"LOW": 22.0, "MEDIUM": 55.0, "HIGH": 82.0}
            ml_base = ml_base_scores.get(ml_pred.ml_risk_tier)
            if ml_base is not None:
                risk_score = round(min(100.0, ml_base + rule_delta + hazard_delta), 1)
        elif not is_ambiguous_match and (observable_road_attrs >= 3 or adjustments or active_verified):
            risk_score = round(min(100.0, geometry_base + rule_delta + hazard_delta), 1)

        if risk_score is None:
            final_tier = "UNKNOWN"
        elif risk_score >= 70.0:
            final_tier = "HIGH"
        elif risk_score >= 42.0:
            final_tier = "MEDIUM"
        else:
            final_tier = "LOW"

        # 6. Explicit Data State & Freshness Breakdown (P1.3)
        any_stale_hazard = any(
            compute_freshness_status(
                h.get("reported_at"), h.get("expires_at"), now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS
            )
            == "stale"
            for h in active_verified
        )
        ood_flags = getattr(ml_pred, "ood_flags", []) or []

        if map_match_status == "unmatched" or (final_tier == "UNKNOWN" and observable_road_attrs < 2):
            data_state = "UNKNOWN_NO_COVERAGE"
        elif is_ambiguous_match:
            data_state = "INCOMPLETE_FEATURES"
        elif weather.get("status") != "ok":
            data_state = "PROVIDER_FAILURE"
        elif any_stale_hazard:
            data_state = "STALE_DATA"
        elif ood_flags:
            data_state = "OOD_PREDICTION"
        elif observable_road_attrs < 3:
            data_state = "INCOMPLETE_FEATURES"
        elif final_tier == "LOW":
            data_state = "KNOWN_LOW"
        else:
            data_state = "KNOWN_ELEVATED"

        evidence_sources = [segment.get("data_source") or "osm_road_geometry"]
        if ml_pred.status == "OK":
            evidence_sources.append(
                f"ml_model:{ml_pred.model_version}:{'weighted' if ml_enabled else 'advisory_only'}"
            )
        if adjustments:
            evidence_sources.append("deterministic_geometry_and_vehicle_rules")
        if is_weather_ok:
            evidence_sources.append("open_meteo_live_weather")
        if active_verified:
            evidence_sources.append("verified_community_hazards")
        if active_pending:
            evidence_sources.append("unverified_community_reports_advisory_only")

        if final_tier == "UNKNOWN" or is_ambiguous_match:
            data_confidence = "insufficient"
        elif is_weather_ok and observable_road_attrs >= 4 and not any_stale_hazard:
            data_confidence = "high"
        elif observable_road_attrs >= 2 or adjustments or active_verified:
            data_confidence = "medium"
        else:
            data_confidence = "low"

        # Strictly sanitize all public hazards before returning
        public_verified = [
            serialize_public_hazard(h, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
            for h in active_verified
        ]
        public_pending = [
            serialize_public_hazard(h, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
            for h in active_pending
        ]

        return {
            "segment": self._serialize_dt_fields(segment),
            "selected_vehicle": vehicle_category,
            "compatibility_status": compatibility_status,
            "is_vehicle_prohibited": is_vehicle_prohibited,
            "prohibition_reasons": prohibition_reasons,
            "final_risk_tier": final_tier,
            "risk_color": RISK_COLOR_MAP[final_tier],
            "risk_score": risk_score,
            "risk_score_type": "relative_heuristic_not_crash_probability",
            "map_match_status": map_match_status,
            "data_state": data_state,
            "data_confidence": data_confidence,
            "ml_scoring_mode": "enabled_weighted" if ml_enabled else "advisory_only",
            "speed_advisory": speed_advisory,
            "ml_prediction": ml_pred.model_dump(),
            "contextual_assessment": {
                "assessment_type": "rule_based_contextual",
                "weather": weather,
                "adjustments": adjustments,
                "hgv_prohibited": is_vehicle_prohibited and vehicle_category == "heavy_vehicle",
                "recommended_precautions": precautions,
            },
            "verified_hazards": public_verified,
            "unverified_reports": public_pending,
            "evidence_sources": evidence_sources,
            "last_updated_utc": now.isoformat(),
        }
