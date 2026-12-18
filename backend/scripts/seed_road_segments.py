"""Idempotent MongoDB seeder for pre-ingested Tamil Nadu OSM road segments."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pymongo import UpdateOne

from backend.app.db.indexes import ensure_indexes
from backend.app.db.mongo import close_db, connect_db

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SEGMENTS_PATH = ROOT_DIR / "data" / "processed" / "tamilnadu_road_segments.json"


async def seed_segments() -> int:
    if not SEGMENTS_PATH.exists():
        raise FileNotFoundError(
            f"{SEGMENTS_PATH} not found. Run `python -m data.ingest_osm_corridors` first."
        )

    segments = json.loads(SEGMENTS_PATH.read_text(encoding="utf-8"))
    db = await connect_db()
    await ensure_indexes(db)

    batch_size = 500
    total_upserted = 0
    for i in range(0, len(segments), batch_size):
        batch = segments[i : i + batch_size]
        ops = [
            UpdateOne({"segment_id": seg["segment_id"]}, {"$set": seg}, upsert=True)
            for seg in batch
        ]
        if ops:
            await db["road_segments"].bulk_write(ops, ordered=False)
            total_upserted += len(ops)

    await close_db()
    print(f"[SEED] Upserted {total_upserted:,} road segments into MongoDB road_segments.")
    return total_upserted


if __name__ == "__main__":
    asyncio.run(seed_segments())
