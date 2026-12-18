"""Community Hazard Reporting endpoints with privacy separation & spatial duplicate detection."""

from __future__ import annotations

import ipaddress
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from backend.app.config import get_settings
from backend.app.db.mongo import get_database
from backend.app.db.transactions import run_atomic_workflow
from backend.app.schemas import (
    ensure_utc,
    serialize_admin_report,
    serialize_owner_report,
    serialize_public_hazard,
    serialize_verification_for_admin,
    serialize_verification_for_owner,
)
from backend.app.security import get_current_user, get_optional_user
from backend.app.services.geo_utils import find_docs_near_point

router = APIRouter(prefix="/reports", tags=["Community Hazard Reports"])

HazardCategory = Literal[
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
]


def _validate_safe_https_image_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError("image_url must be a valid https:// URL.")
    host = (parsed.hostname or "").lower()
    if not host or host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or host.endswith(".local"):
        raise ValueError("image_url host is not permitted.")
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            raise ValueError("image_url cannot reference private or internal IP addresses.")
    except ValueError as exc:
        # Not an IP literal (normal DNS hostname) unless the message explicitly rejected a private IP
        if "private or internal" in str(exc):
            raise
    return cleaned


class CreateHazardReportRequest(BaseModel):
    category: HazardCategory
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    description: str = Field(..., min_length=4, max_length=500)
    segment_id: Optional[str] = Field(default=None, max_length=120)
    image_url: Optional[str] = Field(default=None, max_length=500)
    reported_while_stopped: bool = Field(
        default=True,
        description="Safety confirmation that user is safely stopped while reporting",
    )
    client_report_id: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Optional client-generated idempotency key for safe offline sync retries",
    )

    @field_validator("image_url")
    @classmethod
    def check_image_url(cls, v: Optional[str]) -> Optional[str]:
        return _validate_safe_https_image_url(v)


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_hazard_report(
    req: CreateHazardReportRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # Idempotent replay support for offline queue sync
    if req.client_report_id:
        existing_idem = await db["hazard_reports"].find_one(
            {"client_report_id": req.client_report_id, "user_id": user["user_id"]},
            {"_id": 0},
        )
        if existing_idem:
            return {
                "is_duplicate": False,
                "idempotent_replay": True,
                "linked_report_id": existing_idem["report_id"],
                "message": "Report already synced for this client_report_id.",
                "report": serialize_owner_report(existing_idem, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS),
            }

    cutoff = now - timedelta(hours=settings.DUPLICATE_WINDOW_HOURS)

    # Spatial duplicate detection: same category within configured metre radius and time window
    nearby = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=req.lat,
        lon=req.lon,
        radius_m=settings.DUPLICATE_RADIUS_M,
        base_filter={
            "category": req.category,
            "status": {"$in": ["pending", "verified"]},
        },
        limit=10,
    )
    for cand in nearby:
        exp_at = cand.get("expires_at")
        if isinstance(exp_at, datetime):
            if exp_at.tzinfo is None:
                exp_at = exp_at.replace(tzinfo=timezone.utc)
            if exp_at <= now:
                continue
        rep_at = cand.get("reported_at")
        if isinstance(rep_at, datetime):
            if rep_at.tzinfo is None:
                rep_at = rep_at.replace(tzinfo=timezone.utc)
            if rep_at >= cutoff:
                await db["hazard_reports"].update_one(
                    {"report_id": cand["report_id"]},
                    {
                        "$inc": {"confirmations_count": 1},
                        "$set": {"updated_at": now},
                    },
                )
                updated = await db["hazard_reports"].find_one({"report_id": cand["report_id"]}, {"_id": 0})
                is_same_owner = updated.get("user_id") == user["user_id"] or user.get("role") == "authority_admin"
                serialized = (
                    serialize_owner_report(updated, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
                    if is_same_owner
                    else serialize_public_hazard(updated, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
                )
                return {
                    "is_duplicate": True,
                    "idempotent_replay": False,
                    "linked_report_id": cand["report_id"],
                    "message": (
                        f"Matching recent report found within {int(settings.DUPLICATE_RADIUS_M)}m; "
                        "confirmation count incremented."
                    ),
                    "report": serialized,
                }

    report_id = str(uuid.uuid4())
    doc: Dict[str, Any] = {
        "report_id": report_id,
        "user_id": user["user_id"],
        "reporter_name": user.get("full_name"),
        "segment_id": req.segment_id,
        "category": req.category,
        "location": {"type": "Point", "coordinates": [float(req.lon), float(req.lat)]},
        "description": req.description.strip(),
        "image_url": req.image_url,
        "status": "pending",  # Unverified by default; requires authority verification
        "duplicate_of_id": None,
        "confirmations_count": 1,
        "reported_while_stopped": req.reported_while_stopped,
        "reported_at": now,
        "updated_at": now,
        "expires_at": now + timedelta(days=settings.DEFAULT_REPORT_FRESHNESS_DAYS),
    }
    if req.client_report_id:
        doc["client_report_id"] = req.client_report_id
        doc["idem_compound_key"] = f"{user['user_id']}:{req.client_report_id}"
    log_id = str(uuid.uuid4())
    audit_doc = {
        "log_id": log_id,
        "actor_id": user["user_id"],
        "action": "HAZARD_REPORT_SUBMITTED",
        "entity_type": "hazard_report",
        "entity_id": report_id,
        "metadata": {"category": req.category},
        "created_at": now,
    }

    async def _insert_report(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["hazard_reports"].insert_one(doc, **kwargs)

    async def _rollback_report():
        await db["hazard_reports"].delete_one({"report_id": report_id})

    async def _insert_audit(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["audit_logs"].insert_one(audit_doc, **kwargs)

    async def _rollback_audit():
        await db["audit_logs"].delete_one({"log_id": log_id})

    await run_atomic_workflow(
        db,
        [
            (_insert_report, _rollback_report),
            (_insert_audit, _rollback_audit),
        ],
    )
    return {
        "is_duplicate": False,
        "idempotent_replay": False,
        "linked_report_id": None,
        "message": "Hazard report submitted as unverified (pending authority review).",
        "report": serialize_owner_report(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS),
    }


@router.get("")
async def list_reports(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    mine: bool = Query(default=False),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    min_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    min_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    max_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    max_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    skip: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=50, ge=1, le=200),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    query: Dict[str, Any] = {}

    if mine:
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Login required for mine=true.")
        query["user_id"] = user["user_id"]
        if status_filter:
            query["status"] = status_filter
    else:
        if status_filter:
            if status_filter == "rejected" and (user is None or user.get("role") != "authority_admin"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Rejected hazard reports are restricted to authority administrators.",
                )
            query["status"] = status_filter
        else:
            query["status"] = {"$in": ["verified", "pending", "resolved"]}

    if category:
        query["category"] = category

    dt_filter: Dict[str, Any] = {}
    if date_from:
        parsed_from = ensure_utc(date_from)
        if parsed_from is None:
            raise HTTPException(status_code=422, detail="Invalid date_from ISO timestamp.")
        dt_filter["$gte"] = parsed_from
    if date_to:
        parsed_to = ensure_utc(date_to)
        if parsed_to is None:
            raise HTTPException(status_code=422, detail="Invalid date_to ISO timestamp.")
        dt_filter["$lte"] = parsed_to
    if dt_filter:
        query["reported_at"] = dt_filter

    if None not in (min_lon, min_lat, max_lon, max_lat):
        query["location"] = {
            "$geoWithin": {
                "$box": [[float(min_lon), float(min_lat)], [float(max_lon), float(max_lat)]]  # type: ignore[arg-type]
            }
        }

    total = await db["hazard_reports"].count_documents(query)
    cursor = db["hazard_reports"].find(query, {"_id": 0}).sort("reported_at", -1).skip(skip).limit(limit)

    if mine:
        items = [
            serialize_owner_report(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
            async for doc in cursor
        ]
        scope = "owner_private"
    else:
        items = [
            serialize_public_hazard(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
            async for doc in cursor
        ]
        scope = "public_allowlisted"

    return {
        "scope": scope,
        "count": len(items),
        "total": total,
        "skip": skip,
        "limit": limit,
        "has_more": (skip + len(items)) < total,
        "reports": items,
    }


@router.get("/{report_id}")
async def get_report(
    report_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    """Private report retrieval: strictly restricted to report owner or authority_admin."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    doc = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found.")

    is_admin = user.get("role") == "authority_admin"
    is_owner = doc.get("user_id") == user["user_id"]
    if not (is_admin or is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to access private details of another user's hazard report.",
        )

    ver_cursor = db["verification_records"].find({"report_id": report_id}, {"_id": 0}).sort("created_at", -1)
    verifications: List[Dict[str, Any]] = []
    async for v in ver_cursor:
        verifications.append(
            serialize_verification_for_admin(v) if is_admin else serialize_verification_for_owner(v)
        )

    report_payload = (
        serialize_admin_report(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
        if is_admin
        else serialize_owner_report(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
    )
    return {
        "report": report_payload,
        "verification_history": verifications,
    }


@router.patch("/{report_id}/resolve")
async def resolve_report(
    report_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    settings = get_settings()
    doc = await db["hazard_reports"].find_one({"report_id": report_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found.")

    if doc.get("user_id") != user["user_id"] and user.get("role") != "authority_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to resolve this report.")

    now = datetime.now(timezone.utc)
    prev_snapshot = {
        "status": doc.get("status"),
        "resolved_at": doc.get("resolved_at"),
        "updated_at": doc.get("updated_at"),
    }
    log_id = str(uuid.uuid4())
    audit_doc = {
        "log_id": log_id,
        "actor_id": user["user_id"],
        "action": "HAZARD_REPORT_RESOLVED",
        "entity_type": "hazard_report",
        "entity_id": report_id,
        "metadata": {},
        "created_at": now,
    }

    async def _update_rep(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["hazard_reports"].update_one(
            {"report_id": report_id},
            {"$set": {"status": "resolved", "resolved_at": now, "updated_at": now}},
            **kwargs,
        )

    async def _rollback_rep():
        await db["hazard_reports"].update_one({"report_id": report_id}, {"$set": prev_snapshot})

    async def _insert_log(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["audit_logs"].insert_one(audit_doc, **kwargs)

    async def _rollback_log():
        await db["audit_logs"].delete_one({"log_id": log_id})

    await run_atomic_workflow(
        db,
        [
            (_update_rep, _rollback_rep),
            (_insert_log, _rollback_log),
        ],
    )
    updated = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    return serialize_owner_report(updated, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
