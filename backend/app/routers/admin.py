"""RBAC-protected Authority / Administration Dashboard endpoints with atomic verification & aggregation."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from backend.app.config import get_settings
from backend.app.db.mongo import get_database
from backend.app.db.transactions import run_atomic_workflow
from backend.app.schemas import ensure_utc, serialize_admin_report, serialize_verification_for_admin
from backend.app.security import require_admin

router = APIRouter(prefix="/admin", tags=["Authority Administration"])


class ReviewReportRequest(BaseModel):
    action: Literal["verify", "reject", "resolve", "mark_duplicate"]
    notes: str = Field(default="", max_length=500)
    duplicate_of_id: Optional[str] = Field(default=None, max_length=120)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


@router.get("/reports/queue")
async def get_admin_report_queue(
    status_filter: str = Query(default="pending", alias="status"),
    category: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=100, ge=1, le=300),
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    query: Dict[str, Any] = {} if status_filter == "all" else {"status": status_filter}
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

    total = await db["hazard_reports"].count_documents(query)
    cursor = db["hazard_reports"].find(query, {"_id": 0}).sort("reported_at", -1).skip(skip).limit(limit)

    reports: List[Dict[str, Any]] = [
        serialize_admin_report(doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS)
        async for doc in cursor
    ]
    return {
        "count": len(reports),
        "total": total,
        "skip": skip,
        "limit": limit,
        "has_more": (skip + len(reports)) < total,
        "reports": reports,
    }


@router.patch("/reports/{report_id}/review")
async def review_hazard_report(
    report_id: str,
    req: ReviewReportRequest,
    admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # Idempotent replay support so duplicate retry never creates duplicate verification/audit entries
    if req.idempotency_key:
        existing_ver = await db["verification_records"].find_one(
            {"idempotency_key": req.idempotency_key},
            {"_id": 0},
        )
        if existing_ver:
            updated_doc = await db["hazard_reports"].find_one({"report_id": existing_ver["report_id"]}, {"_id": 0})
            return {
                "idempotent_replay": True,
                "report": serialize_admin_report(updated_doc, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS),
                "verification_record": serialize_verification_for_admin(existing_ver),
            }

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

    prev_snapshot = {
        "status": doc.get("status"),
        "updated_at": doc.get("updated_at"),
        "resolved_at": doc.get("resolved_at"),
        "duplicate_of_id": doc.get("duplicate_of_id"),
    }

    update_fields: Dict[str, Any] = {
        "status": new_status,
        "updated_at": now,
    }
    if req.action == "resolve":
        update_fields["resolved_at"] = now
    if req.action == "mark_duplicate" and req.duplicate_of_id:
        update_fields["duplicate_of_id"] = req.duplicate_of_id

    ver_id = str(uuid.uuid4())
    ver_doc: Dict[str, Any] = {
        "verification_id": ver_id,
        "report_id": report_id,
        "admin_user_id": admin["user_id"],
        "admin_email": admin["email"],
        "action": req.action,
        "new_status": new_status,
        "notes": req.notes.strip(),
        "created_at": now,
    }
    if req.idempotency_key:
        ver_doc["idempotency_key"] = req.idempotency_key
    log_id = str(uuid.uuid4())
    audit_doc = {
        "log_id": log_id,
        "actor_id": admin["user_id"],
        "action": f"ADMIN_REPORT_{req.action.upper()}",
        "entity_type": "hazard_report",
        "entity_id": report_id,
        "metadata": {"new_status": new_status, "notes": req.notes.strip()},
        "created_at": now,
    }

    async def _update_report(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["hazard_reports"].update_one({"report_id": report_id}, {"$set": update_fields}, **kwargs)

    async def _rollback_report():
        await db["hazard_reports"].update_one({"report_id": report_id}, {"$set": prev_snapshot})

    async def _insert_ver(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["verification_records"].insert_one(ver_doc, **kwargs)

    async def _rollback_ver():
        await db["verification_records"].delete_one({"verification_id": ver_id})

    async def _insert_audit(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["audit_logs"].insert_one(audit_doc, **kwargs)

    async def _rollback_audit():
        await db["audit_logs"].delete_one({"log_id": log_id})

    await run_atomic_workflow(
        db,
        [
            (_update_report, _rollback_report),
            (_insert_ver, _rollback_ver),
            (_insert_audit, _rollback_audit),
        ],
    )

    updated = await db["hazard_reports"].find_one({"report_id": report_id}, {"_id": 0})
    return {
        "idempotent_replay": False,
        "report": serialize_admin_report(updated, now=now, stale_age_days=settings.STALE_REPORT_AGE_DAYS),
        "verification_record": serialize_verification_for_admin(ver_doc),
    }


@router.get("/analytics/overview")
async def get_admin_analytics_overview(
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    """Server-side aggregated analytics (never loads entire hazard_reports collection into memory)."""
    now = datetime.now(timezone.utc)
    cutoff_24h = now - timedelta(hours=24)
    cutoff_7d = now - timedelta(days=7)

    status_counts: Dict[str, int] = {}
    async for row in db["hazard_reports"].aggregate(
        [{"$group": {"_id": {"$ifNull": ["$status", "unknown"]}, "count": {"$sum": 1}}}]
    ):
        status_counts[str(row["_id"])] = int(row["count"])

    category_counts: Dict[str, int] = {}
    async for row in db["hazard_reports"].aggregate(
        [{"$group": {"_id": {"$ifNull": ["$category", "other"]}, "count": {"$sum": 1}}}]
    ):
        category_counts[str(row["_id"])] = int(row["count"])

    top_segments: List[Dict[str, Any]] = []
    async for row in db["hazard_reports"].aggregate(
        [
            {"$match": {"segment_id": {"$ne": None}}},
            {"$group": {"_id": "$segment_id", "reports_count": {"$sum": 1}}},
            {"$sort": {"reports_count": -1}},
            {"$limit": 10},
        ]
    ):
        if row.get("_id"):
            top_segments.append({"segment_id": str(row["_id"]), "reports_count": int(row["reports_count"])})

    total_reports = await db["hazard_reports"].count_documents({})
    under_24h = await db["hazard_reports"].count_documents({"reported_at": {"$gte": cutoff_24h}})
    d1_to_7 = await db["hazard_reports"].count_documents({"reported_at": {"$gte": cutoff_7d, "$lt": cutoff_24h}})
    over_7d = await db["hazard_reports"].count_documents({"reported_at": {"$lt": cutoff_7d}})

    freshness = {
        "under_24h": int(under_24h),
        "1_to_7_days": int(d1_to_7),
        "over_7_days": int(over_7d),
    }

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
            "total": int(total_reports),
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
    skip: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=50, ge=1, le=200),
    _admin: Dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    total = await db["audit_logs"].count_documents({})
    cursor = db["audit_logs"].find({}, {"_id": 0}).sort("created_at", -1).skip(skip).limit(limit)
    logs: List[Dict[str, Any]] = []
    async for doc in cursor:
        item = dict(doc)
        if isinstance(item.get("created_at"), datetime):
            item["created_at"] = item["created_at"].isoformat()
        logs.append(item)
    return {
        "count": len(logs),
        "total": total,
        "skip": skip,
        "limit": limit,
        "has_more": (skip + len(logs)) < total,
        "logs": logs,
    }
