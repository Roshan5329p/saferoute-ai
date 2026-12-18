"""Authentication and user profile endpoints with atomic registration + compensating rollback."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field

from backend.app.config import get_settings
from backend.app.db.mongo import get_database
from backend.app.db.transactions import run_atomic_workflow
from backend.app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    default_vehicle_category: Literal["two_wheeler", "car", "heavy_vehicle"] = "car"
    admin_secret: Optional[str] = Field(
        default=None,
        description="Optional bootstrap secret to register an authority_admin account",
    )


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    preferred_voice_alerts: Optional[bool] = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Dict[str, Any]


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest, db: Any = Depends(get_database)) -> AuthResponse:
    email_norm = req.email.strip().lower()
    existing = await db["users"].find_one({"email": email_norm})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    settings = get_settings()
    role = "rider"
    if req.admin_secret is not None:
        if settings.ADMIN_BOOTSTRAP_SECRET and req.admin_secret == settings.ADMIN_BOOTSTRAP_SECRET:
            role = "authority_admin"
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid admin bootstrap secret.",
            )

    now = datetime.now(timezone.utc)
    user_id = str(uuid.uuid4())
    user_doc = {
        "user_id": user_id,
        "email": email_norm,
        "password_hash": hash_password(req.password),
        "full_name": req.full_name.strip(),
        "role": role,
        "preferred_voice_alerts": True,
        "created_at": now,
        "updated_at": now,
    }
    default_vehicle_id = str(uuid.uuid4())
    vehicle_doc = {
        "vehicle_id": default_vehicle_id,
        "user_id": user_id,
        "category": req.default_vehicle_category,
        "label": f"My {req.default_vehicle_category.replace('_', ' ').title()}",
        "height_m": 3.8 if req.default_vehicle_category == "heavy_vehicle" else None,
        "weight_tons": 12.0 if req.default_vehicle_category == "heavy_vehicle" else None,
        "width_m": 2.4 if req.default_vehicle_category == "heavy_vehicle" else None,
        "is_active": True,
        "created_at": now,
    }

    async def _insert_user(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["users"].insert_one(user_doc, **kwargs)

    async def _rollback_user():
        await db["users"].delete_one({"user_id": user_id})

    async def _insert_vehicle(session: Any):
        kwargs = {"session": session} if session is not None else {}
        await db["vehicles"].insert_one(vehicle_doc, **kwargs)

    async def _rollback_vehicle():
        await db["vehicles"].delete_one({"vehicle_id": default_vehicle_id})

    await run_atomic_workflow(
        db,
        [
            (_insert_user, _rollback_user),
            (_insert_vehicle, _rollback_vehicle),
        ],
    )

    token = create_access_token(user_id=user_id, email=email_norm, role=role)
    safe_user = {k: v for k, v in user_doc.items() if k not in {"_id", "password_hash"}}
    safe_user["created_at"] = now.isoformat()
    safe_user["updated_at"] = now.isoformat()
    return AuthResponse(access_token=token, user=safe_user)


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, db: Any = Depends(get_database)) -> AuthResponse:
    email_norm = req.email.strip().lower()
    user = await db["users"].find_one({"email": email_norm})
    if not user or not verify_password(req.password, user.get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    token = create_access_token(user_id=user["user_id"], email=user["email"], role=user["role"])
    safe_user = {k: v for k, v in user.items() if k not in {"_id", "password_hash"}}
    for dt_key in ("created_at", "updated_at"):
        if isinstance(safe_user.get(dt_key), datetime):
            safe_user[dt_key] = safe_user[dt_key].isoformat()
    return AuthResponse(access_token=token, user=safe_user)


@router.get("/me")
async def get_me(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    out = dict(user)
    for dt_key in ("created_at", "updated_at"):
        if isinstance(out.get(dt_key), datetime):
            out[dt_key] = out[dt_key].isoformat()
    return out


@router.patch("/me")
async def update_me(
    req: ProfileUpdateRequest,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_database),
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {}
    if req.full_name is not None:
        updates["full_name"] = req.full_name.strip()
    if req.preferred_voice_alerts is not None:
        updates["preferred_voice_alerts"] = req.preferred_voice_alerts

    if updates:
        updates["updated_at"] = datetime.now(timezone.utc)
        await db["users"].update_one({"user_id": user["user_id"]}, {"$set": updates})

    updated = await db["users"].find_one({"user_id": user["user_id"]}, {"_id": 0, "password_hash": 0})
    for dt_key in ("created_at", "updated_at"):
        if isinstance(updated.get(dt_key), datetime):
            updated[dt_key] = updated[dt_key].isoformat()
    return updated
