"""MongoDB Atlas / Motor async connection manager for SafeRoute AI."""

from __future__ import annotations

from typing import Any, Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from backend.app.config import get_settings


class MongoManager:
    client: Optional[AsyncIOMotorClient] = None
    db: Optional[AsyncIOMotorDatabase] = None


_manager = MongoManager()


async def connect_db() -> AsyncIOMotorDatabase:
    settings = get_settings()
    uri = (settings.MONGODB_URI or "").strip()
    if not uri:
        raise RuntimeError(
            "MONGODB_URI is not configured. Set a valid MongoDB Atlas (or local MongoDB) "
            "connection string in backend/.env before starting the SafeRoute AI backend."
        )
    if _manager.client is None:
        _manager.client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=10000)
        _manager.db = _manager.client[settings.MONGODB_DB_NAME]
        # Verify connectivity eagerly so misconfigured credentials fail loudly at startup
        await _manager.client.admin.command("ping")
    return _manager.db  # type: ignore[return-value]


async def close_db() -> None:
    if _manager.client is not None:
        _manager.client.close()
        _manager.client = None
        _manager.db = None


def get_database() -> Any:
    """FastAPI dependency returning the active Motor database (or test override)."""
    if _manager.db is None:
        raise RuntimeError("Database connection has not been initialized.")
    return _manager.db


def is_mock_database(db: Any) -> bool:
    mod = type(db).__module__.lower()
    delegate_mod = type(getattr(db, "delegate", db)).__module__.lower()
    return ("mongomock" in mod) or ("mongomock" in delegate_mod)
