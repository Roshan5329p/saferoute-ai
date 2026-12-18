"""Community Hazard Reporting endpoints with 75m duplicate detection & verification history."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from backend.app.db.mongo import get_database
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

DUPLICATE_RADIUS_M = 75.0
DUPLICATE_WINDOW_HOURS = 48
DEFAULT_FRESHNESS_DAYS = 14


def _serialize_report(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in doc.items() if k != "_id"}
    for key in ("reported_at", "updated_at", "expires_at", "resolved_at"):
        if isinstance(out.get(key), datetime):
            out[key] = out[key].isoformat()
    out["is_verified"] = out.get("status") == "verified"
    out["trust_label"] = (
        "Verified hazard"
        if out.get("status") == "verified"
        else ("Unverified community report" if out.get("status") == "pending" else str(out.get("status")))
    )
    return out


class CreateHazardReportRequest(BaseModel):
    category: HazardCategory
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    description: str = Field(..., min_length=4, max_length=500)
    segment_id: Optional[str] = None
    image_url: Optional[str] = Field(default=None, max_length=500)
    reported_while_stopped: bool = Field(
        default=True,
        description="Safety confirmation that user is safely stopped while reporting",
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_hazard_report(
    req: CreateHazardReportRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=DUPLICATE_WINDOW_HOURS)

    # Spatial duplicate detection: same category within 75m and last 48h (pending or verified)
    nearby = await find_docs_near_point(
        db=db,
        collection_name="hazard_reports",
        geo_field="location",
        lat=req.lat,
        lon=req.lon,
        radius_m=DUPLICATE_RADIUS_M,
        base_filter={
            "category": req.category,
            "status": {"$in": ["pending", "verified"]},
        },
        limit=10,
    )
    for cand in nearby:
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
                return {
                    "is_duplicate": True,
                    "linked_report_id": cand["report_id"],
                    "message": "Matching recent report found within 75m; confirmation count incremented.",
                    "report": _serialize_report(updated),
                }

    report_id = str(uuid.uuid4())
    doc = {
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
        "expires_at": now + timedelta(days=DEFAULT_FRESHNESS_DAYS),
    }
    await db["hazard_reports"].insert_one(doc)
    await db["audit_logs"].insert_one(
        {
            "log_id": str(uuid.uuid4()),
            "actor_id": user["user_id"],
            "action": "HAZARD_REPORT_SUBMITTED",
            "entity_type": "hazard_report",
            "entity_id": report_id,
            "metadata": {"category": req.category},
            "created_at": now,
        }
    )
    return {
        "is_duplicate": False,
        "linked_report_id": None,
        "message": "Hazard report submitted as unverified (pending authority review).",
        "report": _serialize_report(doc),
    }


@router.get("")
async def list_reports(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category: Optional[str] = Query(default=None),
    mine: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    query: Dict[str, Any] = {}
    if status_filter:
        query["status"] = status_filter
    if category:
        query["category"] = category
    if mine:
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Login required for mine=true.")
        query["user_id"] = user["user_id"]

    cursor = db["hazard_reports"].find(query, {"_id": 0}).sort("reported_at", -1).limit(limit)
    items = [_serialize_report(doc) async for doc in cursor]
    return {"count": len(items), "reports": items}


@router.get("/{report_id}")
async def get_report(report_id: str, db: Any = Depends(get_database)) -> Dict[str, Any]:
    doc = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found.")

    ver_cursor = db["verification_records"].find({"report_id": report_id}, {"_id": 0}).sort("created_at", -1)
    verifications: List[Dict[str, Any]] = []
    async for v in ver_cursor:
        item = dict(v)
        if isinstance(item.get("created_at"), datetime):
            item["created_at"] = item["created_at"].isoformat()
        verifications.append(item)

    return {
        "report": _serialize_report(doc),
        "verification_history": verifications,
    }


@router.patch("/{report_id}/resolve")
async def resolve_report(
    report_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    doc = await db["hazard_reports"].find_one({"report_id": report_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found.")

    if doc.get("user_id") != user["user_id"] and user.get("role") != "authority_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to resolve this report.")

    now = datetime.now(timezone.utc)
    await db["hazard_reports"].update_one(
        {"report_id": report_id},
        {"$set": {"status": "resolved", "resolved_at": now, "updated_at": now}},
    )
    await db["audit_logs"].insert_one(
        {
            "log_id": str(uuid.uuid4()),
            "actor_id": user["user_id"],
            "action": "HAZARD_REPORT_RESOLVED",
            "entity_type": "hazard_report",
            "entity_id": report_id,
            "metadata": {},
            "created_at": now,
        }
    )
    updated = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    return _serialize_report(updated)
