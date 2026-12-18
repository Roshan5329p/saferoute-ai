"""Vehicle profile management endpoints (Two-Wheeler, Car, Heavy Vehicle)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from backend.app.db.mongo import get_database
from backend.app.security import get_current_user

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])


class CreateVehicleRequest(BaseModel):
    category: Literal["two_wheeler", "car", "heavy_vehicle"]
    label: str = Field(..., min_length=2, max_length=80)
    height_m: Optional[float] = Field(default=None, ge=0.5, le=6.0)
    weight_tons: Optional[float] = Field(default=None, ge=0.05, le=80.0)
    width_m: Optional[float] = Field(default=None, ge=0.4, le=4.0)
    set_active: bool = True


def _serialize_vehicle(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in doc.items() if k != "_id"}
    if isinstance(out.get("created_at"), datetime):
        out["created_at"] = out["created_at"].isoformat()
    return out


@router.get("")
async def list_vehicles(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    cursor = db["vehicles"].find({"user_id": user["user_id"]}, {"_id": 0})
    items: List[Dict[str, Any]] = [_serialize_vehicle(doc) async for doc in cursor]
    return {"count": len(items), "vehicles": items}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_vehicle(
    req: CreateVehicleRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if req.set_active:
        await db["vehicles"].update_many(
            {"user_id": user["user_id"]},
            {"$set": {"is_active": False}},
        )

    vehicle_doc = {
        "vehicle_id": str(uuid.uuid4()),
        "user_id": user["user_id"],
        "category": req.category,
        "label": req.label.strip(),
        "height_m": req.height_m if req.height_m is not None else (3.8 if req.category == "heavy_vehicle" else None),
        "weight_tons": req.weight_tons if req.weight_tons is not None else (12.0 if req.category == "heavy_vehicle" else None),
        "width_m": req.width_m if req.width_m is not None else (2.4 if req.category == "heavy_vehicle" else None),
        "is_active": req.set_active,
        "created_at": now,
    }
    await db["vehicles"].insert_one(vehicle_doc)
    return _serialize_vehicle(vehicle_doc)


@router.patch("/{vehicle_id}/select")
async def select_vehicle(
    vehicle_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    target = await db["vehicles"].find_one({"vehicle_id": vehicle_id, "user_id": user["user_id"]})
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    await db["vehicles"].update_many(
        {"user_id": user["user_id"]},
        {"$set": {"is_active": False}},
    )
    await db["vehicles"].update_one(
        {"vehicle_id": vehicle_id, "user_id": user["user_id"]},
        {"$set": {"is_active": True}},
    )
    updated = await db["vehicles"].find_one({"vehicle_id": vehicle_id}, {"_id": 0})
    return _serialize_vehicle(updated)


@router.delete("/{vehicle_id}", status_code=status.HTTP_200_OK)
async def delete_vehicle(
    vehicle_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, str]:
    target = await db["vehicles"].find_one({"vehicle_id": vehicle_id, "user_id": user["user_id"]})
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    await db["vehicles"].delete_one({"vehicle_id": vehicle_id, "user_id": user["user_id"]})
    return {"deleted_vehicle_id": vehicle_id}
