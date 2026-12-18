"""Explicit allowlisted Pydantic schemas and privacy-preserving serializers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel

SUPPORTED_VEHICLES = ("two_wheeler", "car", "heavy_vehicle")
VALID_HAZARD_CATEGORIES = {
    "pothole",
    "damaged_road",
    "loose_gravel",
    "waterlogging",
    "flooding",
    "oil_spill",
    "fallen_tree",
    "road_obstruction",
    "poor_lighting",
    "dangerous_curve",
    "other",
}


def ensure_utc(dt: Any) -> Optional[datetime]:
    if isinstance(dt, datetime):
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    if isinstance(dt, str):
        try:
            parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def compute_freshness_status(
    reported_at: Any,
    expires_at: Any,
    now: Optional[datetime] = None,
    stale_age_days: int = 7,
) -> Literal["fresh", "aging", "stale", "expired"]:
    now = now or datetime.now(timezone.utc)
    exp_dt = ensure_utc(expires_at)
    if exp_dt is not None and exp_dt <= now:
        return "expired"
    rep_dt = ensure_utc(reported_at)
    if rep_dt is None:
        return "stale"
    age = now - rep_dt
    if age > timedelta(days=stale_age_days):
        return "stale"
    if age > timedelta(hours=24):
        return "aging"
    return "fresh"


def _round_point_approx(location: Any, decimals: int = 4) -> Optional[Dict[str, Any]]:
    """Generalize Point coordinates (~11m at 4 decimals) for public safety feeds."""
    if not isinstance(location, dict):
        return None
    coords = location.get("coordinates")
    if isinstance(coords, (list, tuple)) and len(coords) >= 2:
        return {
            "type": "Point",
            "coordinates": [round(float(coords[0]), decimals), round(float(coords[1]), decimals)],
        }
    return None


def _iso_or_none(val: Any) -> Optional[str]:
    dt = ensure_utc(val)
    return dt.isoformat() if dt is not None else (str(val) if val is not None else None)


def _trust_label(status_val: str) -> str:
    if status_val == "verified":
        return "Verified hazard"
    if status_val == "pending":
        return "Unverified community report"
    return status_val


class PublicHazardSummary(BaseModel):
    """Strictly allowlisted public hazard payload — zero PII or private report fields."""

    report_id: str
    category: str
    location: Optional[Dict[str, Any]] = None
    location_precision: str = "approx_11m"
    segment_id: Optional[str] = None
    status: str
    is_verified: bool
    trust_label: str
    confirmations_count: int = 1
    reported_at: Optional[str] = None
    expires_at: Optional[str] = None
    freshness_status: str
    distance_m: Optional[float] = None


class OwnerReportView(PublicHazardSummary):
    """Reporter-private view including their description, image URL, and resolve capability."""

    location_precision: str = "exact"
    description: str
    image_url: Optional[str] = None
    reported_while_stopped: bool = True
    updated_at: Optional[str] = None
    resolved_at: Optional[str] = None
    can_resolve: bool = False


class AdminReportView(OwnerReportView):
    """Authority-only moderation view with reporter audit reference and age."""

    user_id: Optional[str] = None
    reporter_name: Optional[str] = None
    duplicate_of_id: Optional[str] = None
    age_hours: Optional[float] = None


def serialize_public_hazard(doc: Dict[str, Any], now: Optional[datetime] = None, stale_age_days: int = 7) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    st = str(doc.get("status", "pending"))
    model = PublicHazardSummary(
        report_id=str(doc.get("report_id", "")),
        category=str(doc.get("category", "other")),
        location=_round_point_approx(doc.get("location"), decimals=4),
        segment_id=doc.get("segment_id"),
        status=st,
        is_verified=(st == "verified"),
        trust_label=_trust_label(st),
        confirmations_count=int(doc.get("confirmations_count", 1)),
        reported_at=_iso_or_none(doc.get("reported_at")),
        expires_at=_iso_or_none(doc.get("expires_at")),
        freshness_status=compute_freshness_status(doc.get("reported_at"), doc.get("expires_at"), now, stale_age_days),
        distance_m=float(doc["distance_m"]) if doc.get("distance_m") is not None else None,
    )
    return model.model_dump()


def serialize_owner_report(doc: Dict[str, Any], now: Optional[datetime] = None, stale_age_days: int = 7) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    st = str(doc.get("status", "pending"))
    loc = doc.get("location")
    exact_loc = (
        {"type": "Point", "coordinates": [float(loc["coordinates"][0]), float(loc["coordinates"][1])]}
        if isinstance(loc, dict) and isinstance(loc.get("coordinates"), (list, tuple)) and len(loc["coordinates"]) >= 2
        else None
    )
    model = OwnerReportView(
        report_id=str(doc.get("report_id", "")),
        category=str(doc.get("category", "other")),
        location=exact_loc,
        segment_id=doc.get("segment_id"),
        status=st,
        is_verified=(st == "verified"),
        trust_label=_trust_label(st),
        confirmations_count=int(doc.get("confirmations_count", 1)),
        reported_at=_iso_or_none(doc.get("reported_at")),
        expires_at=_iso_or_none(doc.get("expires_at")),
        freshness_status=compute_freshness_status(doc.get("reported_at"), doc.get("expires_at"), now, stale_age_days),
        distance_m=float(doc["distance_m"]) if doc.get("distance_m") is not None else None,
        description=str(doc.get("description", "")),
        image_url=doc.get("image_url"),
        reported_while_stopped=bool(doc.get("reported_while_stopped", True)),
        updated_at=_iso_or_none(doc.get("updated_at")),
        resolved_at=_iso_or_none(doc.get("resolved_at")),
        can_resolve=st in {"pending", "verified"},
    )
    return model.model_dump()


def serialize_admin_report(doc: Dict[str, Any], now: Optional[datetime] = None, stale_age_days: int = 7) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    owner_data = serialize_owner_report(doc, now=now, stale_age_days=stale_age_days)
    rep_dt = ensure_utc(doc.get("reported_at"))
    age_h = round(max(0.0, (now - rep_dt).total_seconds() / 3600.0), 1) if rep_dt is not None else None
    model = AdminReportView(
        **owner_data,
        user_id=doc.get("user_id"),
        reporter_name=doc.get("reporter_name"),
        duplicate_of_id=doc.get("duplicate_of_id"),
        age_hours=age_h,
    )
    return model.model_dump()


def serialize_verification_for_owner(v: Dict[str, Any]) -> Dict[str, Any]:
    """Sanitized status transition log without exposing admin user IDs or emails."""
    return {
        "verification_id": str(v.get("verification_id", "")),
        "action": str(v.get("action", "")),
        "new_status": str(v.get("new_status", "")),
        "notes": str(v.get("notes", "")),
        "created_at": _iso_or_none(v.get("created_at")),
    }


def serialize_verification_for_admin(v: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "verification_id": str(v.get("verification_id", "")),
        "report_id": str(v.get("report_id", "")),
        "admin_user_id": v.get("admin_user_id"),
        "admin_email": v.get("admin_email"),
        "action": str(v.get("action", "")),
        "new_status": str(v.get("new_status", "")),
        "notes": str(v.get("notes", "")),
        "created_at": _iso_or_none(v.get("created_at")),
    }
