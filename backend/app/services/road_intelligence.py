"""Central Road Segment Intelligence Engine shared by Segment Profiles and Route Optimizer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ml.src.inference import MLInferenceService, SegmentMLRequest

RISK_COLOR_MAP = {
    "LOW": "#16A34A",
    "MEDIUM": "#D97706",
    "HIGH": "#DC2626",
    "UNKNOWN": "#64748B",
}


class RoadIntelligenceEngine:
    """Combines ML severity predictions, deterministic OSM geometry rules, live weather, and hazards."""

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
    ) -> Dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        vehicle_specs = vehicle_specs or {}

        # 1. ML Layer (strictly pre-crash observable attributes; returns UNKNOWN if <3 core features)
        ml_req = SegmentMLRequest(
            segment_id=segment.get("segment_id"),
            vehicle_category=vehicle_category,  # type: ignore[arg-type]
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

        # 2. Deterministic Vehicle Compatibility & Contextual Rules
        adjustments: List[Dict[str, str]] = []
        precautions: List[str] = []
        prohibition_reasons: List[str] = []
        is_vehicle_prohibited = False

        road_geom = (segment.get("road_geometry") or "").lower()
        surface = (segment.get("surface") or "").lower()
        lit = segment.get("lit")
        is_bridge = bool(segment.get("is_bridge"))
        width_m = segment.get("width_m")
        maxheight_m = segment.get("maxheight_m")
        maxweight_t = segment.get("maxweight_t")
        maxspeed_kmh = segment.get("maxspeed_kmh")
        hgv_allowed = segment.get("hgv_allowed", True)
        curvature = float(segment.get("curvature_deg_per_km") or 0.0)
        min_radius_m = segment.get("min_curve_radius_m")
        junction_density = float(segment.get("junction_density") or 0.0)
        area_type = (segment.get("area_type") or "").lower()

        is_wet = weather.get("status") == "ok" and weather.get("road_surface") == "wet"
        is_fog = weather.get("status") == "ok" and (
            weather.get("canonical_weather") == "mist_fog"
            or (weather.get("visibility_m") is not None and float(weather["visibility_m"]) < 1000.0)
        )
        is_dark = weather.get("status") == "ok" and (not weather.get("is_day", True))

        # Hard Heavy-Vehicle Restriction & Physical Clearance Checks
        if vehicle_category == "heavy_vehicle":
            if hgv_allowed is False:
                is_vehicle_prohibited = True
                prohibition_reasons.append("Heavy vehicles prohibited per OSM access/hgv tags.")
            if maxheight_m is not None and vehicle_specs.get("height_m") is not None:
                if float(vehicle_specs["height_m"]) > float(maxheight_m):
                    is_vehicle_prohibited = True
                    prohibition_reasons.append(
                        f"Vehicle height ({vehicle_specs['height_m']}m) exceeds maxheight ({maxheight_m}m)."
                    )
            if maxweight_t is not None and vehicle_specs.get("weight_tons") is not None:
                if float(vehicle_specs["weight_tons"]) > float(maxweight_t):
                    is_vehicle_prohibited = True
                    prohibition_reasons.append(
                        f"Vehicle weight ({vehicle_specs['weight_tons']}t) exceeds maxweight ({maxweight_t}t)."
                    )
            if width_m is not None and vehicle_specs.get("width_m") is not None:
                if float(vehicle_specs["width_m"]) > float(width_m):
                    is_vehicle_prohibited = True
                    prohibition_reasons.append(
                        f"Vehicle width ({vehicle_specs['width_m']}m) exceeds road width ({width_m}m)."
                    )
            if is_bridge and width_m is not None and float(width_m) < 5.5:
                is_vehicle_prohibited = True
                prohibition_reasons.append(f"Narrow bridge clearance ({width_m}m) unsuitable for heavy vehicles.")

            if is_vehicle_prohibited:
                adjustments.append(
                    {
                        "rule": "HGV_PROHIBITED",
                        "detail": " ".join(prohibition_reasons),
                    }
                )
                precautions.append("Route prohibited/unsuitable for heavy vehicles — use alternative corridor.")

            if min_radius_m is not None and float(min_radius_m) < 80.0:
                adjustments.append(
                    {
                        "rule": "TIGHT_CURVE_HGV",
                        "detail": f"Tight turning radius (~{min_radius_m}m) raises rollover/off-tracking risk for heavy vehicles.",
                    }
                )
                precautions.append("Heavy vehicles: slow well before curve entry and watch trailer tracking.")

        # Shared Geometry & Weather Rules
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

        # Two-Wheeler Specific Concerns
        if vehicle_category == "two_wheeler":
            if surface in {"gravel", "unpaved", "dirt", "sand", "cobblestone", "mud"}:
                adjustments.append(
                    {
                        "rule": "TWO_WHEELER_LOOSE_SURFACE",
                        "detail": f"Loose/unpaved surface ({surface}) compromises two-wheeler traction.",
                    }
                )
                precautions.append("Two-wheelers: avoid sudden front braking or sharp lean angles on loose surface.")
            if any(h.get("category") in {"pothole", "loose_gravel", "oil_spill", "waterlogging"} for h in verified_hazards):
                adjustments.append(
                    {
                        "rule": "TWO_WHEELER_SURFACE_HAZARD",
                        "detail": "Verified surface hazard (pothole/gravel/oil/waterlogging) poses acute stability risk for two-wheelers.",
                    }
                )
                precautions.append("Two-wheelers: scan pavement ahead and slow down near verified surface hazards.")

        # Car Specific Concerns
        if vehicle_category == "car":
            if width_m is not None and float(width_m) < 5.0:
                adjustments.append(
                    {
                        "rule": "NARROW_CARRIAGEWAY",
                        "detail": f"Narrow road width (~{width_m}m) leaves limited passing clearance.",
                    }
                )
                precautions.append("Narrow roadway — slow when passing oncoming traffic.")
            if any(h.get("category") in {"flooding", "waterlogging"} for h in verified_hazards):
                adjustments.append(
                    {
                        "rule": "CAR_FLOOD_WATERLOGGING",
                        "detail": "Verified flooding/waterlogging reported on segment.",
                    }
                )
                precautions.append("Avoid driving through standing water of unknown depth.")

        if verified_hazards and not any(a["rule"].endswith("HAZARD") for a in adjustments):
            precautions.append(f"{len(verified_hazards)} verified community hazard(s) active on/near this segment.")

        # 3. Qualitative Speed Advisory (NEVER invent legal speed limits)
        if maxspeed_kmh is not None:
            speed_advisory = {
                "tagged_osm_maxspeed_kmh": int(maxspeed_kmh),
                "source": "osm_maxspeed_tag",
                "advisory_text": (
                    f"OSM-tagged speed reference: {int(maxspeed_kmh)} km/h (always obey posted local signage). "
                    + ("Reduce speed below posted reference for road/weather hazards." if adjustments or verified_hazards else "")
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
                        if (adjustments or verified_hazards)
                        else "Maintain safe rural/highway speed suited to visibility and stopping distance."
                    )
                ),
            }

        # 4. Transparent Risk Score & Final Tier
        ml_base_scores = {"LOW": 22.0, "MEDIUM": 55.0, "HIGH": 82.0}
        base_score = ml_base_scores.get(ml_pred.ml_risk_tier)
        rule_delta = min(32.0, len(adjustments) * 14.0)
        hazard_delta = min(28.0, len(verified_hazards) * 16.0)
        prohib_delta = 30.0 if is_vehicle_prohibited else 0.0

        if base_score is None:
            if is_vehicle_prohibited or adjustments or verified_hazards:
                risk_score: Optional[float] = round(min(100.0, 38.0 + rule_delta + hazard_delta + prohib_delta), 1)
            else:
                risk_score = None
        else:
            risk_score = round(min(100.0, base_score + rule_delta + hazard_delta + prohib_delta), 1)

        if is_vehicle_prohibited:
            final_tier = "HIGH"
        elif risk_score is None:
            final_tier = "UNKNOWN"
        elif risk_score >= 70.0:
            final_tier = "HIGH"
        elif risk_score >= 42.0:
            final_tier = "MEDIUM"
        else:
            final_tier = "LOW"

        # 5. Evidence Sources & Data Confidence
        evidence_sources = [segment.get("data_source") or "osm_road_geometry"]
        if ml_pred.status == "OK":
            evidence_sources.append(f"ml_model:{ml_pred.model_version}")
        if adjustments:
            evidence_sources.append("deterministic_geometry_and_vehicle_rules")
        if weather.get("status") == "ok":
            evidence_sources.append("open_meteo_live_weather")
        if verified_hazards:
            evidence_sources.append("verified_community_hazards")
        if unverified_reports:
            evidence_sources.append("unverified_community_reports_advisory_only")

        if final_tier == "UNKNOWN":
            data_confidence = "insufficient"
        elif ml_pred.status == "OK" and weather.get("status") == "ok" and segment.get("surface") and segment.get("width_m"):
            data_confidence = "high"
        elif ml_pred.status == "OK" or adjustments:
            data_confidence = "medium"
        else:
            data_confidence = "low"

        return {
            "segment": self._serialize_dt_fields(segment),
            "selected_vehicle": vehicle_category,
            "final_risk_tier": final_tier,
            "risk_color": RISK_COLOR_MAP[final_tier],
            "risk_score": risk_score,
            "data_confidence": data_confidence,
            "is_vehicle_prohibited": is_vehicle_prohibited,
            "prohibition_reasons": prohibition_reasons,
            "speed_advisory": speed_advisory,
            "ml_prediction": ml_pred.model_dump(),
            "contextual_assessment": {
                "assessment_type": "rule_based_contextual",
                "weather": weather,
                "adjustments": adjustments,
                "hgv_prohibited": is_vehicle_prohibited,
                "recommended_precautions": precautions,
            },
            "verified_hazards": [self._serialize_dt_fields(h) for h in verified_hazards],
            "unverified_reports": [self._serialize_dt_fields(h) for h in unverified_reports],
            "evidence_sources": evidence_sources,
            "last_updated_utc": now.isoformat(),
        }
