"""RBAC-protected Authority / Administration Dashboard endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from backend.app.db.mongo import get_database
from backend.app.routers.reports import _serialize_report
from backend.app.security import require_admin

router = APIRouter(prefix="/admin", tags=["Authority Administration"])


class ReviewReportRequest(BaseModel):
    action: Literal["verify", "reject", "resolve", "mark_duplicate"]
    notes: str = Field(default="", max_length=500)
    duplicate_of_id: Optional[str] = None


@router.get("/reports/queue")
async def get_admin_report_queue(
    status_filter: str = Query(default="pending", alias="status"),
    limit: int = Query(default=100, ge=1, le=300),
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    query = {} if status_filter == "all" else {"status": status_filter}
    cursor = db["hazard_reports"].find(query, {"_id": 0}).sort("reported_at", -1).limit(limit)

    reports: List[Dict[str, Any]] = []
    async for doc in cursor:
        item = _serialize_report(doc)
        rep_at = doc.get("reported_at")
        if isinstance(rep_at, datetime):
            if rep_at.tzinfo is None:
                rep_at = rep_at.replace(tzinfo=timezone.utc)
            item["age_hours"] = round((now - rep_at).total_seconds() / 3600.0, 1)
        reports.append(item)

    return {"count": len(reports), "reports": reports}


@router.patch("/reports/{report_id}/review")
async def review_hazard_report(
    report_id: str,
    req: ReviewReportRequest,
    admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    doc = await db["hazard_reports"].find_one({"report_id": report_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hazard report not found.")

    action_to_status = {
        "verify": "verified",
        "reject": "rejected",
        "resolve": "resolved",
        "mark_duplicate": "rejected",
    }
    new_status = action_to_status[req.action]
    now = datetime.now(timezone.utc)

    update_fields: Dict[str, Any] = {
        "status": new_status,
        "updated_at": now,
    }
    if req.action == "resolve":
        update_fields["resolved_at"] = now
    if req.action == "mark_duplicate" and req.duplicate_of_id:
        update_fields["duplicate_of_id"] = req.duplicate_of_id

    await db["hazard_reports"].update_one({"report_id": report_id}, {"$set": update_fields})

    ver_doc = {
        "verification_id": str(uuid.uuid4()),
        "report_id": report_id,
        "admin_user_id": admin["user_id"],
        "admin_email": admin["email"],
        "action": req.action,
        "new_status": new_status,
        "notes": req.notes.strip(),
        "created_at": now,
    }
    await db["verification_records"].insert_one(ver_doc)
    await db["audit_logs"].insert_one(
        {
            "log_id": str(uuid.uuid4()),
            "actor_id": admin["user_id"],
            "action": f"ADMIN_REPORT_{req.action.upper()}",
            "entity_type": "hazard_report",
            "entity_id": report_id,
            "metadata": {"new_status": new_status, "notes": req.notes.strip()},
            "created_at": now,
        }
    )

    updated = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    return {
        "report": _serialize_report(updated),
        "verification_record": {k: v for k, v in ver_doc.items() if k != "_id"} | {"created_at": now.isoformat()},
    }


@router.get("/analytics/overview")
async def get_admin_analytics_overview(
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    all_reports = [doc async for doc in db["hazard_reports"].find({}, {"_id": 0})]

    status_counts: Dict[str, int] = {}
    category_counts: Dict[str, int] = {}
    freshness = {"under_24h": 0, "1_to_7_days": 0, "over_7_days": 0}
    segment_counts: Dict[str, int] = {}

    for r in all_reports:
        st = str(r.get("status", "unknown"))
        cat = str(r.get("category", "other"))
        status_counts[st] = status_counts.get(st, 0) + 1
        category_counts[cat] = category_counts.get(cat, 0) + 1

        seg_id = r.get("segment_id")
        if seg_id:
            segment_counts[seg_id] = segment_counts.get(seg_id, 0) + 1

        rep_at = r.get("reported_at")
        if isinstance(rep_at, datetime):
            if rep_at.tzinfo is None:
                rep_at = rep_at.replace(tzinfo=timezone.utc)
            age = now - rep_at
            if age <= timedelta(hours=24):
                freshness["under_24h"] += 1
            elif age <= timedelta(days=7):
                freshness["1_to_7_days"] += 1
            else:
                freshness["over_7_days"] += 1

    top_segments = [
        {"segment_id": sid, "reports_count": cnt}
        for sid, cnt in sorted(segment_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    ]

    total_segments = await db["road_segments"].count_documents({})
    total_users = await db["users"].count_documents({})
    total_routes = await db["routes"].count_documents({})
    total_journeys = await db["user_journeys"].count_documents({})

    models = []
    async for m in db["ml_model_versions"].find({"is_active": True}, {"_id": 0}):
        if isinstance(m.get("synced_at_utc"), datetime):
            m["synced_at_utc"] = m["synced_at_utc"].isoformat()
        models.append(m)

    return {
        "generated_at_utc": now.isoformat(),
        "reports_summary": {
            "total": len(all_reports),
            "by_status": status_counts,
            "by_category": category_counts,
            "freshness_buckets": freshness,
            "top_reported_segments": top_segments,
        },
        "data_coverage": {
            "road_segments_count": total_segments,
            "registered_users_count": total_users,
            "generated_routes_count": total_routes,
            "recorded_journeys_count": total_journeys,
        },
        "ml_models": models,
    }


@router.get("/audit-logs")
async def get_admin_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    cursor = db["audit_logs"].find({}, {"_id": 0}).sort("created_at", -1).limit(limit)
    logs: List[Dict[str, Any]] = []
    async for doc in cursor:
        item = dict(doc)
        if isinstance(item.get("created_at"), datetime):
            item["created_at"] = item["created_at"].isoformat()
        logs.append(item)
    return {"count": len(logs), "logs": logs}
