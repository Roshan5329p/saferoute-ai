"""CLI utility to verify MongoDB Atlas connectivity and 2dsphere index creation."""

from __future__ import annotations

import asyncio

from backend.app.config import get_settings
from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import close_db, connect_db
from backend.app.db.sync_models import sync_ml_models_to_db
from ml.src.api import get_ml_service


async def _verify() -> None:
    settings = get_settings()
    print(f"Target database: {settings.MONGODB_DB_NAME}")
    db = await connect_db()
    await ensure_indexes(db)
    ml_svc = get_ml_service()
    await sync_ml_models_to_db(db, ml_svc)
    collections = await db.list_collection_names()
    print("MongoDB ping & 2dsphere index creation SUCCEEDED.")
    print(f"Collections present ({len(collections)}): {sorted(collections)}")
    await close_db()


if __name__ == "__main__":
    asyncio.run(_verify())
